"""Import anything into the library: documents, spreadsheets, slides, images, scans, folders."""
import csv
import hashlib
import html
import io
import json
import mimetypes
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config, db, ocr, winsys

_ocr_mod = ocr
from .textnorm import fix_visual_arabic

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".log", ".ini", ".html", ".htm", ".rtf"}
DOC_EXT = {".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".xlsm"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".webp"}
SUPPORTED = TEXT_EXT | DOC_EXT | IMG_EXT
MAX_FILE = 300 * 1024 * 1024

KIND_BY_EXT = {**{e: "document" for e in DOC_EXT | TEXT_EXT}, **{e: "image" for e in IMG_EXT}}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ extractors
def _pdf_text(path: Path, ocr: bool = True) -> tuple[str, dict]:
    use_ocr, ocr = ocr, _ocr_mod
    import pymupdf
    info = {"pages": 0, "ocr_pages": 0}
    parts = []
    need_ocr = []
    with pymupdf.open(str(path)) as doc:
        info["pages"] = doc.page_count
        for i, page in enumerate(doc):
            t = fix_visual_arabic(page.get_text("text", sort=True)).strip()
            if len(t) < 20 and use_ocr:
                need_ocr.append(i)
                parts.append("")
            else:
                parts.append(t)
        if need_ocr:
            tmpdir = config.SCANS_DIR / ("pdf-" + uuid.uuid4().hex[:8])
            tmpdir.mkdir(parents=True, exist_ok=True)
            try:
                imgs = []
                for i in need_ocr[:200]:
                    pix = doc[i].get_pixmap(dpi=220)
                    p = tmpdir / f"p{i}.png"
                    pix.save(str(p))
                    imgs.append((i, p))
                for i, p in imgs:
                    try:
                        text, _ = ocr.ocr_images([str(p)])
                        parts[i] = text
                        info["ocr_pages"] += 1
                    except RuntimeError as e:
                        info["ocr_error"] = str(e)
                        break
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)
    pages = [f"— صفحة {i + 1} —\n{t}" if len(parts) > 1 else t for i, t in enumerate(parts) if t]
    return "\n\n".join(pages), info


def _docx_text(path: Path) -> str:
    import docx
    d = docx.Document(str(path))
    out = []
    body = d.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t = "".join(n.text or "" for n in child.iter() if n.tag.endswith("}t"))
            if t.strip():
                out.append(t)
        elif tag == "tbl":
            for tr in child.iter():
                if tr.tag.endswith("}tr"):
                    cells = []
                    for tc in tr.iterchildren():
                        if tc.tag.endswith("}tc"):
                            cells.append(" ".join((n.text or "") for n in tc.iter() if n.tag.endswith("}t")).strip())
                    if any(cells):
                        out.append(" | ".join(cells))
    for s in d.sections:
        for part in (s.header, s.footer):
            try:
                for p in part.paragraphs:
                    if p.text.strip() and p.text not in out:
                        out.insert(0, p.text) if part is s.header else out.append(p.text)
            except Exception:
                pass
    return "\n".join(out)


def _pptx_text(path: Path) -> str:
    from pptx import Presentation
    prs = Presentation(str(path))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        lines = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    lines.append(t)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            n = slide.notes_slide.notes_text_frame.text.strip()
            if n:
                lines.append("ملاحظات: " + n)
        if lines:
            out.append(f"— شريحة {i} —\n" + "\n".join(lines))
    return "\n\n".join(out)


def _xlsx_text(path: Path, max_rows: int = 5000) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"— ورقة: {ws.title} —")
        n = 0
        for row in ws.iter_rows(values_only=True):
            vals = ["" if v is None else str(v) for v in row]
            while vals and vals[-1] == "":
                vals.pop()
            if any(vals):
                out.append("\t".join(vals))
                n += 1
                if n >= max_rows:
                    out.append("… (اقتُطعت بقية الصفوف)")
                    break
    wb.close()
    return "\n".join(out)


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    ext = path.suffix.lower()
    if ext in (".html", ".htm"):
        text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
        text = re.sub(r"(?s)<br\s*/?>|</p>|</div>|</h\d>|</li>|</tr>", "\n", text)
        text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n\n", text)
    elif ext == ".rtf":
        text = re.sub(r"\\'([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("cp1256", "replace"), text)
        text = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", text)
    elif ext == ".json":
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=1)
        except ValueError:
            pass
    return text.strip()


def _image_text(path: Path) -> tuple[str, dict]:
    info = {}
    src = path
    tmp = None
    if path.suffix.lower() in (".webp", ".gif", ".tif", ".tiff"):
        # Windows OCR decodes most formats, but normalise unusual ones to PNG
        from PIL import Image
        tmp = config.SCANS_DIR / (uuid.uuid4().hex + ".png")
        with Image.open(path) as im:
            im.convert("RGB").save(tmp)
        src = tmp
    try:
        text, lang = ocr.ocr_images([str(src)])
        info["ocr_lang"] = lang
        return text, info
    except RuntimeError as e:
        info["ocr_error"] = str(e)
        return "", info
    finally:
        if tmp and tmp.exists():
            tmp.unlink()


def extract(path: Path) -> tuple[str, dict]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _pdf_text(path)
    if ext == ".docx":
        return _docx_text(path), {}
    if ext == ".doc":
        # old Word format: convert through Microsoft Word when it is installed
        tmp = config.DATA_DIR / "incoming" / (uuid.uuid4().hex[:8] + ".docx")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        try:
            winsys.word_convert(str(path), str(tmp), "docx")
            return _docx_text(tmp), {"converted": "word"}
        except Exception as e:
            return "", {"error": "ملفات ‎.doc‎ تحتاج Microsoft Word للتحويل: %s" % e}
        finally:
            if tmp.exists():
                tmp.unlink()
    if ext == ".pptx":
        return _pptx_text(path), {}
    if ext in (".xlsx", ".xlsm"):
        return _xlsx_text(path), {}
    if ext in IMG_EXT:
        return _image_text(path)
    if ext in TEXT_EXT:
        return _read_text_file(path), {}
    return "", {"unsupported": True}


# ------------------------------------------------------------------ import
def import_file(path: str | Path, source: str = "ملف", copy: bool = True, tags: str = "", category: str = "",
                title: str = "", kind: str = "") -> dict:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("الملف غير موجود: %s" % path)
    size = path.stat().st_size
    if size > MAX_FILE:
        raise ValueError("الملف أكبر من الحد المسموح (300 ميجابايت).")
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise ValueError("نوع الملف غير مدعوم: %s" % ext)
    sha = sha256_file(path)
    dup = db.find_by_sha(sha)
    if dup:
        return {"id": dup["id"], "title": dup["title"], "duplicate": True}
    stored = ""
    if copy:
        config.ensure_dirs()
        sub = config.FILES_DIR / time.strftime("%Y-%m")
        sub.mkdir(parents=True, exist_ok=True)
        dest = sub / f"{sha[:12]}{ext}"
        if not dest.exists():
            shutil.copy2(path, dest)
        stored = str(dest)
    text, info = extract(path)
    item_id = db.add_item(kind=kind or KIND_BY_EXT.get(ext, "document"), title=title or path.stem, content=text,
                          source=source, file_path=stored or str(path), original_path=str(path),
                          mime=mimetypes.guess_type(path.name)[0] or ext.lstrip("."), tags=tags, category=category,
                          size=size, sha256=sha)
    return {"id": item_id, "title": title or path.stem, "chars": len(text), **info}


def import_bytes(name: str, data: bytes, source: str = "رفع", tags: str = "") -> dict:
    config.ensure_dirs()
    safe = re.sub(r'[\\/:*?"<>|]+', "_", Path(name).name) or "file"
    tmp = config.DATA_DIR / "incoming"
    tmp.mkdir(exist_ok=True)
    p = tmp / (uuid.uuid4().hex[:8] + "-" + safe)
    p.write_bytes(data)
    try:
        res = import_file(p, source=source, tags=tags, title=Path(safe).stem)
        return res
    finally:
        try:
            p.unlink()
        except OSError:
            pass


def add_note(title: str, content: str, kind: str = "note", tags: str = "", category: str = "", source: str = "إدخال يدوي") -> int:
    return db.add_item(kind=kind, title=title or content[:60], content=content, tags=tags, category=category, source=source,
                       size=len(content.encode("utf-8")))


# ------------------------------------------------------------------ background folder import jobs
_jobs: dict[str, dict] = {}


def start_folder_import(folder: str, recursive: bool = True, exts: list[str] | None = None, source: str = "مجلد") -> str:
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError("المجلد غير موجود.")
    job_id = uuid.uuid4().hex[:10]
    allowed = {("." + e.lstrip(".")).lower() for e in exts} if exts else SUPPORTED
    _jobs[job_id] = {"id": job_id, "folder": str(root), "status": "scanning", "total": 0, "done": 0, "added": 0,
                     "duplicates": 0, "errors": [], "current": "", "cancel": False, "started": time.time()}
    threading.Thread(target=_run_folder_job, args=(job_id, root, recursive, allowed, source), daemon=True).start()
    return job_id


def _run_folder_job(job_id, root: Path, recursive: bool, allowed: set, source: str):
    job = _jobs[job_id]
    try:
        files = []
        it = root.rglob("*") if recursive else root.glob("*")
        for p in it:
            if job["cancel"]:
                break
            try:
                if p.is_file() and p.suffix.lower() in allowed and not p.name.startswith(("~$", ".")):
                    files.append(p)
            except OSError:
                continue
            if len(files) >= 20000:
                break
        job["total"] = len(files)
        job["status"] = "importing"
        for p in files:
            if job["cancel"]:
                job["status"] = "cancelled"
                return
            job["current"] = p.name
            try:
                r = import_file(p, source=source, tags=root.name)
                if r.get("duplicate"):
                    job["duplicates"] += 1
                else:
                    job["added"] += 1
            except Exception as e:  # keep going on bad files
                if len(job["errors"]) < 200:
                    job["errors"].append(f"{p.name}: {e}")
            job["done"] += 1
        job["status"] = "done"
    except Exception as e:
        job["status"] = "error"
        job["errors"].append(str(e))
    finally:
        job["current"] = ""


def job_status(job_id: str) -> dict | None:
    j = _jobs.get(job_id)
    return {k: v for k, v in j.items() if k != "cancel"} if j else None


def cancel_job(job_id: str) -> None:
    if job_id in _jobs:
        _jobs[job_id]["cancel"] = True


# ------------------------------------------------------------------ scanning batches
def scan_to_library(paths: list[str], title: str = "", make_pdf: bool = True) -> dict:
    """Combine scanned pages into a PDF, OCR them and store as one library item."""
    import pymupdf
    from PIL import Image
    config.ensure_dirs()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    title = title or ("مستند ممسوح " + time.strftime("%Y-%m-%d %H:%M"))
    text, lang, err = "", "", ""
    try:
        text, lang = ocr.ocr_images(paths)
    except RuntimeError as e:
        err = str(e)
    stored = paths[0]
    if make_pdf:
        pdf_path = config.FILES_DIR / time.strftime("%Y-%m")
        pdf_path.mkdir(parents=True, exist_ok=True)
        pdf_path = pdf_path / f"scan-{stamp}.pdf"
        doc = pymupdf.open()
        for p in paths:
            with Image.open(p) as im:
                w, h = im.size
            page = doc.new_page(width=w * 72 / 200, height=h * 72 / 200)
            page.insert_image(page.rect, filename=p)
        doc.save(str(pdf_path), deflate=True)
        doc.close()
        stored = str(pdf_path)
    sha = sha256_file(Path(stored))
    item_id = db.add_item(kind="scan", title=title, content=text, source="ماسح ضوئي", file_path=stored,
                          original_path=stored, mime="application/pdf" if make_pdf else "image/png",
                          size=Path(stored).stat().st_size, sha256=sha)
    return {"id": item_id, "title": title, "chars": len(text), "ocr_lang": lang, "ocr_error": err, "file": stored}


def export_csv_bytes(columns: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")
