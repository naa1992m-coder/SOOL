"""Tidy a folder the user chooses: sort files into sub-folders by document type and/or year, and
optionally give them clear names. Always previewed first; every applied move is logged and can be undone.
"""
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config, db, device_index, ingest, recognize, security

SCHEMA = """
CREATE TABLE IF NOT EXISTS organize_log(
  id INTEGER PRIMARY KEY,
  batch TEXT NOT NULL,
  folder TEXT NOT NULL,
  src TEXT NOT NULL,
  dst TEXT NOT NULL,
  ts REAL NOT NULL,
  undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS organize_batch ON organize_log(batch);
"""
GROUPS = [
    ("مستندات Word", {".docx", ".doc", ".rtf", ".odt"}), ("ملفات PDF", {".pdf"}),
    ("جداول", {".xlsx", ".xlsm", ".xls", ".csv"}), ("عروض تقديمية", {".pptx", ".ppt"}),
    ("صور", {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".heic"}),
    ("صوتيات ومرئيات", {".mp3", ".wav", ".m4a", ".ogg", ".mp4", ".avi", ".mov", ".wmv"}),
    ("نصوص", {".txt", ".md", ".json", ".xml", ".html", ".htm"}), ("ملفات مضغوطة", {".zip", ".rar", ".7z"}),
]
TEXT_EXTS = {".docx", ".pdf", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".csv", ".rtf", ".html", ".htm"}
SKIP = {"desktop.ini", "thumbs.db"}
MAX_FILES = 1500
PLANS: dict[str, dict] = {}
_lock = threading.Lock()


def init():
    db.conn().executescript(SCHEMA)
    db.conn().commit()


def check_folder(folder: str) -> Path:
    p = Path(folder or "").expanduser()
    if not str(folder or "").strip() or not p.is_dir():
        raise ValueError("المجلد غير موجود: %s" % folder)
    rp = p.resolve()
    low = str(rp).lower()
    if rp.parent == rp or any(x in low for x in ("\\windows", "program files", "programdata", "\\appdata")):
        raise PermissionError("لا يُسمح بترتيب مجلدات النظام أو جذر القرص. اختر مجلد عمل محددًا.")
    for base in (config.DATA_DIR, config.INSTALL_DIR):
        try:
            b = base.resolve()
        except OSError:
            continue
        if rp == b or b in rp.parents or rp in b.parents:
            raise PermissionError("لا يُسمح بترتيب مجلدات التطبيق نفسه.")
    if rp == Path.home().resolve():
        raise PermissionError("اختر مجلدًا داخل المستندات أو سطح المكتب بدل مجلد المستخدم كاملًا.")
    return rp


def group_of(ext: str) -> str:
    for name, exts in GROUPS:
        if ext in exts:
            return name
    return "أخرى"


def _quick_text(p: Path) -> str:
    ext = p.suffix.lower()
    if ext not in TEXT_EXTS or p.stat().st_size > 60 * 1024 * 1024:
        return ""
    try:
        if ext == ".pdf":
            return ingest._pdf_text(p, ocr=False)[0][:6000]
        return (ingest.extract(p)[0] or "")[:6000]
    except Exception:
        return ""


def _files(root: Path, recursive: bool) -> list[Path]:
    out = []
    try:
        outdir = config.OUTPUT_DIR.resolve()
    except OSError:
        outdir = None
    it = root.rglob("*") if recursive else root.iterdir()
    for p in it:
        try:
            if not p.is_file() or p.is_symlink():
                continue
        except OSError:
            continue
        if outdir and outdir in p.parents:
            continue
        rel = p.relative_to(root).parts
        if any(part.startswith((".", "~$")) for part in rel) or p.name.lower() in SKIP or p.suffix.lower() in (".lnk", ".tmp"):
            continue
        out.append(p)
        if len(out) >= MAX_FILES:
            break
    return out


def plan(folder: str, by: str = "type", rename: bool = False, recursive: bool = False) -> dict:
    root = check_folder(folder)
    moves, kept = [], 0
    for p in _files(root, recursive):
        ext = p.suffix.lower()
        text = _quick_text(p)
        dtype = device_index.doc_type_of(p.stem, text) if text else ""
        hij, gre = recognize._years(text) if text else ("", "")
        year = (hij + "هـ") if hij else (gre + "م") if gre else time.strftime("%Y", time.localtime(p.stat().st_mtime)) + "م"
        typ = dtype or group_of(ext)
        sub = {"type": [typ], "year": [year], "type_year": [typ, year], "year_type": [year, typ], "ext": [group_of(ext)]}.get(by, [typ])
        name = p.name
        reason = "النوع: %s" % typ if by in ("type", "type_year", "year_type") else "الصنف: %s" % group_of(ext)
        if by in ("year", "type_year", "year_type"):
            reason += " — السنة: %s" % year
        if rename and text:
            info = {"doc_type": dtype, "subject": recognize._subject(text),
                    "fields": [f for f in recognize.forms.detect_fields_in_text(text) if f["kind"] in ("number", "date")]}
            sug = recognize.suggest_name(info)
            if sug and len(sug) > len(dtype) + 3 and normalize_name(sug) != normalize_name(p.stem):
                name = sug + ext
        dst = root.joinpath(*[recognize.safe_name(s, 60) or "أخرى" for s in sub], name)
        if dst == p:
            kept += 1
            continue
        moves.append({"i": len(moves), "src": str(p), "dst": str(dst), "rel_src": str(p.relative_to(root)),
                      "rel_dst": str(dst.relative_to(root)), "reason": reason, "renamed": name != p.name})
    pid = uuid.uuid4().hex[:10]
    summary = {}
    for m in moves:
        top = Path(m["rel_dst"]).parts[0]
        summary[top] = summary.get(top, 0) + 1
    PLANS[pid] = {"folder": str(root), "moves": moves, "created": time.time()}
    return {"plan_id": pid, "folder": str(root), "moves": moves, "kept": kept, "summary": summary,
            "limited": len(moves) + kept >= MAX_FILES}


def normalize_name(s: str) -> str:
    return re.sub(r"[\s\-_.]+", "", s).lower()


def _unique(dst: Path) -> Path:
    if not dst.exists():
        return dst
    for n in range(2, 1000):
        cand = dst.with_name("%s (%d)%s" % (dst.stem, n, dst.suffix))
        if not cand.exists():
            return cand
    raise FileExistsError(str(dst))


def _repoint(src: str, dst: str) -> None:
    c = db.conn()
    c.execute("UPDATE items SET file_path=? WHERE file_path=?", (dst, src))
    c.execute("UPDATE items SET original_path=? WHERE original_path=?", (dst, src))
    c.execute("DELETE FROM device_files WHERE path=?", (src,))


def apply(plan_id: str, only: list[int] | None = None) -> dict:
    pl = PLANS.get(plan_id)
    if not pl:
        raise ValueError("انتهت صلاحية المعاينة. أعد المعاينة ثم نفّذ.")
    root = check_folder(pl["folder"])
    batch = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    done, errors = 0, []
    sel = set(only) if only else None
    with _lock:
        c = db.conn()
        for m in pl["moves"]:
            if sel is not None and m["i"] not in sel:
                continue
            src, dst = Path(m["src"]), Path(m["dst"])
            try:
                if not src.is_file():
                    raise FileNotFoundError("لم يعد الملف موجودًا")
                if root not in dst.parents:
                    raise PermissionError("وجهة خارج المجلد")
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst = _unique(dst)
                shutil.move(str(src), str(dst))
                c.execute("INSERT INTO organize_log(batch,folder,src,dst,ts) VALUES(?,?,?,?,?)",
                          (batch, str(root), str(src), str(dst), time.time()))
                _repoint(str(src), str(dst))
                done += 1
            except Exception as e:
                errors.append({"file": m["rel_src"], "error": str(e)})
        c.commit()
    PLANS.pop(plan_id, None)
    security.audit("ترتيب ملفات", "%s — %d ملف" % (root, done))
    return {"batch": batch, "moved": done, "errors": errors}


def undo(batch: str) -> dict:
    c = db.conn()
    rows = c.execute("SELECT * FROM organize_log WHERE batch=? AND undone=0 ORDER BY id DESC", (batch,)).fetchall()
    if not rows:
        raise ValueError("لا توجد عملية بهذا الرقم أو تم التراجع عنها مسبقًا.")
    back, errors = 0, []
    with _lock:
        dirs = set()
        for r in rows:
            src, dst = Path(r["src"]), Path(r["dst"])
            try:
                if not dst.is_file():
                    raise FileNotFoundError("نُقل الملف أو حُذف بعد الترتيب")
                src.parent.mkdir(parents=True, exist_ok=True)
                target = _unique(src)
                shutil.move(str(dst), str(target))
                _repoint(str(dst), str(target))
                c.execute("UPDATE organize_log SET undone=1 WHERE id=?", (r["id"],))
                dirs.add(dst.parent)
                back += 1
            except Exception as e:
                errors.append({"file": dst.name, "error": str(e)})
        c.commit()
        root = Path(rows[0]["folder"])
        for d in sorted(dirs, key=lambda x: len(x.parts), reverse=True):   # remove folders we created, if now empty
            while d != root and root in d.parents:
                try:
                    d.rmdir()
                except OSError:
                    break
                d = d.parent
    security.audit("تراجع عن ترتيب ملفات", "%s — %d ملف" % (batch, back))
    return {"restored": back, "errors": errors}


def history(limit: int = 20) -> list[dict]:
    rows = db.conn().execute(
        "SELECT batch, folder, MIN(ts) ts, COUNT(*) n, SUM(undone) undone FROM organize_log GROUP BY batch ORDER BY ts DESC LIMIT ?",
        (limit,)).fetchall()
    return [dict(r) for r in rows]
