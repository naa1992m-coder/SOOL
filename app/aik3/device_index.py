"""Device index (فهرس الجهاز): keeps the library in step with folders the user chooses.

New and changed documents are read, classified (record, telegram, list, letter…), checked
for a classification marking and indexed for search and for answering questions.
Only folders the user adds are read; system and program folders are always skipped.
"""
import os
import re
import threading
import time
from pathlib import Path

from . import db, ingest, security

SCHEMA = """
CREATE TABLE IF NOT EXISTS device_files(
  path TEXT PRIMARY KEY,
  mtime REAL NOT NULL,
  size INTEGER NOT NULL,
  item_id INTEGER,
  doc_type TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'ok',
  error TEXT NOT NULL DEFAULT '',
  indexed REAL NOT NULL
);
"""

DOC_EXTS = [".docx", ".doc", ".pdf", ".xlsx", ".xlsm", ".pptx", ".txt", ".csv", ".rtf", ".md", ".html", ".htm"]
IMG_EXTS = [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"]
SKIP_PARTS = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
              "system volume information", "node_modules", ".git", "__pycache__", "aik3", "temp", "tmp", "cache"}

DOC_TYPES = [
    ("محضر", r"محضر"), ("برقية", r"برقية"), ("تعميم", r"تعميم"), ("أمر إداري", r"أمر\s*إداري|قرار\s*إداري"),
    ("كشف", r"^\s*كشف|كشف\s*(ب|أسماء)|المرشحين|أسماء\s*المتدربين"), ("تقرير", r"تقرير"), ("مذكرة", r"مذكرة"),
    ("طلب إجازة", r"إجاز"), ("عقد", r"\bعقد\b"), ("فاتورة", r"فاتورة"), ("خطاب", r"سعادة|المحترم|السلام عليكم"),
]

STATE = {"running": False, "phase": "", "scanned": 0, "added": 0, "updated": 0, "removed": 0, "errors": 0,
         "current": "", "started": 0.0, "finished": 0.0, "last_error": "", "cancel": False}
_lock = threading.Lock()


def init():
    c = db.conn()
    c.executescript(SCHEMA)
    c.commit()


def settings() -> dict:
    return {
        "folders": db.get_setting("device_folders", []) or [],
        "auto": bool(db.get_setting("device_auto", True)),
        "interval": int(db.get_setting("device_interval_min", 30) or 30),
        "images": bool(db.get_setting("device_images", False)),
        "max_mb": int(db.get_setting("device_max_mb", 50) or 50),
    }


def suggested_folders() -> list[dict]:
    home = Path.home()
    out = []
    for name, label in (("Documents", "المستندات"), ("Desktop", "سطح المكتب"), ("Downloads", "التنزيلات")):
        p = home / name
        if p.is_dir():
            out.append({"path": str(p), "label": label})
    try:
        from .winsys import list_drives
        for d in list_drives():
            if d.get("removable") and d.get("ready"):
                out.append({"path": d["path"], "label": "قرص خارجي " + d["path"]})
    except Exception:
        pass
    return out


def doc_type_of(title: str, text: str) -> str:
    head = title + "\n" + "\n".join(text.splitlines()[:30])
    for name, pat in DOC_TYPES:
        if re.search(pat, head, re.M):
            return name
    return ""


def _skip_name(name: str) -> bool:
    n = name.lower()
    return n in SKIP_PARTS or name.startswith(("~$", ".")) or n in ("thumbs.db", "desktop.ini")


def _walk(folders: list[str], exts: set[str]):
    """Files under the chosen folders; system/program/cache sub-folders below them are skipped.
    (The chosen folder itself is always honoured, wherever it is.)"""
    for f in folders:
        root = Path(f)
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not _skip_name(d)]
            dp = Path(dirpath)
            for fn in filenames:
                if Path(fn).suffix.lower() in exts and not _skip_name(fn):
                    yield dp / fn


def _index_one(p: Path, st, root_name: str) -> str:
    """Returns 'added' | 'updated' | 'same' | 'error'."""
    c = db.conn()
    row = c.execute("SELECT * FROM device_files WHERE path=?", (str(p),)).fetchone()
    if row and abs(row["mtime"] - st.st_mtime) < 1 and row["size"] == st.st_size and row["status"] == "ok":
        return "same"
    if row and row["item_id"]:
        it = db.get_item(row["item_id"])
        if it and it["kind"] == "device":
            db.delete_item(row["item_id"])
    res = ingest.import_file(p, source="فهرس الجهاز", copy=False, tags=root_name, kind="device")
    item_id = res.get("id")
    dtype = ""
    if item_id and not res.get("duplicate"):
        it = db.get_item(item_id)
        dtype = doc_type_of(it["title"], it["content"])
        cls = security.detect_classification(it["content"])
        db.update_item(item_id, category=dtype)
        if cls:
            db.conn().execute("UPDATE items SET classification=? WHERE id=?", (cls, item_id))
            db.conn().commit()
    c.execute("INSERT INTO device_files(path,mtime,size,item_id,doc_type,status,error,indexed) VALUES(?,?,?,?,?,?,?,?) "
              "ON CONFLICT(path) DO UPDATE SET mtime=excluded.mtime,size=excluded.size,item_id=excluded.item_id,"
              "doc_type=excluded.doc_type,status='ok',error='',indexed=excluded.indexed",
              (str(p), st.st_mtime, st.st_size, item_id, dtype, "ok", "", time.time()))
    c.commit()
    return "updated" if row else "added"


def scan(force: bool = False) -> None:
    with _lock:
        if STATE["running"]:
            return
        STATE.update(running=True, phase="يبحث عن الملفات", scanned=0, added=0, updated=0, removed=0, errors=0,
                     current="", started=time.time(), last_error="", cancel=False)
    try:
        init()
        cfg = settings()
        exts = set(DOC_EXTS) | (set(IMG_EXTS) if cfg["images"] else set())
        max_bytes = cfg["max_mb"] * 1024 * 1024
        seen = set()
        STATE["phase"] = "يقرأ المستندات ويفهمها"
        for p in _walk(cfg["folders"], exts):
            if STATE["cancel"]:
                break
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size == 0 or st.st_size > max_bytes:
                continue
            seen.add(str(p))
            STATE["scanned"] += 1
            STATE["current"] = p.name
            root_name = next((Path(f).name or f for f in cfg["folders"] if str(p).startswith(str(Path(f)))), "")
            try:
                r = _index_one(p, st, root_name)
                if r == "added":
                    STATE["added"] += 1
                elif r == "updated":
                    STATE["updated"] += 1
            except Exception as e:
                STATE["errors"] += 1
                STATE["last_error"] = f"{p.name}: {e}"
                db.conn().execute("INSERT INTO device_files(path,mtime,size,status,error,indexed) VALUES(?,?,?,?,?,?) "
                                  "ON CONFLICT(path) DO UPDATE SET status='error',error=excluded.error,mtime=excluded.mtime",
                                  (str(p), st.st_mtime, st.st_size, "error", str(e)[:300], time.time()))
                db.conn().commit()
        if not STATE["cancel"]:
            # files that were deleted or whose folder was removed from the list
            STATE["phase"] = "يحدّث المحذوف"
            c = db.conn()
            for r in c.execute("SELECT path,item_id FROM device_files").fetchall():
                if r["path"] not in seen:
                    if r["item_id"]:
                        it = db.get_item(r["item_id"])
                        if it and it["kind"] == "device":
                            db.delete_item(r["item_id"])
                    c.execute("DELETE FROM device_files WHERE path=?", (r["path"],))
                    STATE["removed"] += 1
            c.commit()
        db.set_setting("device_last_scan", time.time())
        security.audit("فهرسة الجهاز", "جديد %d، محدّث %d، محذوف %d، أخطاء %d" % (STATE["added"], STATE["updated"], STATE["removed"], STATE["errors"]))
    finally:
        STATE.update(running=False, phase="", current="", finished=time.time())


def start_scan(force: bool = False) -> dict:
    if not STATE["running"]:
        threading.Thread(target=scan, args=(force,), daemon=True).start()
        time.sleep(0.1)
    return status()


def cancel() -> None:
    STATE["cancel"] = True


def status() -> dict:
    init()
    c = db.conn()
    by_type = {r["doc_type"] or "أخرى": r["n"] for r in c.execute(
        "SELECT doc_type, COUNT(*) n FROM device_files WHERE status='ok' GROUP BY doc_type ORDER BY n DESC")}
    total = c.execute("SELECT COUNT(*) FROM device_files WHERE status='ok'").fetchone()[0]
    errors = c.execute("SELECT COUNT(*) FROM device_files WHERE status='error'").fetchone()[0]
    classified = c.execute("SELECT COUNT(*) FROM items WHERE kind='device' AND classification IN ('سري','سري للغاية')").fetchone()[0]
    return {**{k: v for k, v in STATE.items() if k != "cancel"}, "total": total, "by_type": by_type, "error_files": errors,
            "classified": classified, "last_scan": db.get_setting("device_last_scan", 0), "settings": settings()}


def recent(limit: int = 50) -> list[dict]:
    init()
    return db.rows_to_list(db.conn().execute(
        "SELECT d.path, d.doc_type, d.status, d.error, d.indexed, d.item_id, i.title, i.classification "
        "FROM device_files d LEFT JOIN items i ON i.id=d.item_id ORDER BY d.indexed DESC LIMIT ?", (limit,)))


def scheduler_loop(stop_event: threading.Event) -> None:
    """Re-index on the user's interval while the app is open, and drive the auto-lock."""
    while not stop_event.wait(30):
        try:
            security.auto_lock_tick()
            from . import netguard
            if netguard.STATE["blocked"]:
                continue
            cfg = settings()
            if not cfg["auto"] or not cfg["folders"] or STATE["running"]:
                continue
            last = float(db.get_setting("device_last_scan", 0) or 0)
            if time.time() - last >= cfg["interval"] * 60:
                scan()
        except Exception:
            continue
