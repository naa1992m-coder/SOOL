"""File recognition: what a file is, what it is about, and where it belongs.

Rules first (document type, classification marking, reference numbers, Hijri dates, labelled
values), then — optionally — the local model for the subject, parties and a short summary.
Nothing the model returns is shown as a fact unless it appears in the file's own text.
"""
import re
import time
from pathlib import Path

from . import db, device_index, forms, ingest, security
from .textnorm import normalize

KINDS = {".docx": "مستند Word", ".doc": "مستند Word قديم", ".pdf": "ملف PDF", ".xlsx": "جدول Excel", ".xlsm": "جدول Excel",
         ".csv": "جدول CSV", ".pptx": "عرض PowerPoint", ".txt": "نص", ".md": "نص", ".rtf": "مستند RTF",
         ".html": "صفحة ويب", ".htm": "صفحة ويب", ".png": "صورة", ".jpg": "صورة", ".jpeg": "صورة", ".bmp": "صورة",
         ".tif": "صورة ممسوحة", ".tiff": "صورة ممسوحة", ".gif": "صورة", ".webp": "صورة",
         ".mp3": "تسجيل صوتي", ".wav": "تسجيل صوتي", ".m4a": "تسجيل صوتي", ".mp4": "فيديو", ".zip": "ملف مضغوط"}
D = r"[0-9٠-٩]"
_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _years(text: str) -> tuple[str, str]:
    """(Hijri year, Gregorian year) found in the text, most frequent first."""
    hij, gre = {}, {}

    def count(y: str):
        if not y.isdigit():
            return
        n = int(y)
        if 1380 <= n <= 1500:
            hij[y] = hij.get(y, 0) + 1
        elif 1950 <= n <= 2100:
            gre[y] = gre.get(y, 0) + 1

    t = text.translate(_TRANS)
    for m in re.finditer(r"(?<!\d)(\d{1,4})\s*/\s*(\d{1,2})\s*/\s*(\d{2,4})(?!\d)", t):
        a, c = m.group(1), m.group(3)
        if len(a) == 4:
            count(a)
        elif len(c) == 4:
            count(c)
        elif len(c) == 2:
            count("14" + c)
    for m in re.finditer(r"(?<![\d/])(\d{4})\s*(هـ|ه|م)(?![ء-ي])", t):
        count(m.group(1))
    top = lambda d: max(d, key=d.get) if d else ""
    return top(hij), top(gre)


def _subject(text: str) -> str:
    m = re.search(r"(?:الموضوع|بشأن|موضوع)\s*[:：/]?\s*(.{4,90}?)(?:\n|$)", text)
    return m.group(1).strip(" .،:") if m else ""


def safe_name(s: str, limit: int = 90) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return s[:limit].strip(" .-")


def suggest_name(info: dict) -> str:
    parts = [info.get("doc_type") or ""]
    subj = info.get("subject") or ""
    if subj:
        parts.append(subj[:60])
    ref = next((f["value"] for f in info.get("fields", []) if f["label"].startswith("رقم المرجع")), "")
    if ref:
        parts.append("رقم " + ref.replace("/", "-"))
    date = next((f["value"] for f in info.get("fields", []) if f["kind"] == "date"), "")
    if date:
        parts.append(date.replace("/", "-").replace(" ", ""))
    name = safe_name(" - ".join(p for p in parts if p))
    return name


def _ai(text: str) -> dict:
    from . import llm
    if llm.status()["status"] != "ready" or len(text.strip()) < 40:
        return {}
    schema = {"type": "object", "properties": {
        "subject": {"type": "string"}, "sender": {"type": "string"}, "recipient": {"type": "string"},
        "summary": {"type": "string"}, "keywords": {"type": "array", "maxItems": 8, "items": {"type": "string"}},
        "action": {"type": "string"}},
        "required": ["subject", "sender", "recipient", "summary", "keywords", "action"]}
    msgs = [{"role": "system", "content":
             "أنت محلل وثائق رسمية دقيق. استخرج من النص فقط دون أي تأليف: الموضوع، الجهة المرسلة، الجهة المرسل إليها، "
             "ملخص في جملتين، كلمات مفتاحية، والإجراء المطلوب إن وُجد. اترك الحقل فارغًا إذا لم يرد في النص."},
            {"role": "user", "content": text[:3500]}]
    try:
        return llm.complete_json(msgs, schema, max_tokens=600) or {}
    except Exception:
        return {}


def _grounded(value: str, text: str) -> bool:
    """A short extracted value is trusted only when its words occur in the document."""
    words = [w for w in normalize(value).split() if len(w) > 2]
    if not words:
        return False
    nt = normalize(text)
    return sum(1 for w in words if w in nt) >= max(1, int(len(words) * 0.6))


def recognize(path: str | Path, use_ai: bool = True, text: str | None = None) -> dict:
    p = Path(path)
    st = p.stat()
    ext = p.suffix.lower()
    meta = {}
    if text is None:
        try:
            text, meta = ingest.extract(p)
        except Exception as e:
            text, meta = "", {"error": str(e)}
    text = text or ""
    info = {
        "path": str(p), "name": p.name, "ext": ext, "kind": KINDS.get(ext, "ملف " + ext.lstrip(".").upper() if ext else "ملف"),
        "size": st.st_size, "modified": st.st_mtime, "chars": len(text), "has_text": bool(text.strip()),
        "doc_type": device_index.doc_type_of(p.stem, text), "classification": security.detect_classification(text),
        "fields": forms.detect_fields_in_text(text)[:25] if text else [], "subject": _subject(text),
        "excerpt": text[:600], "notes": [],
    }
    if meta.get("error"):
        info["notes"].append(meta["error"])
    if meta.get("ocr") or meta.get("ocr_pages"):
        info["notes"].append("قُرئ النص بالتعرف الضوئي (OCR).")
    info["hijri_year"], info["gregorian_year"] = _years(text)
    if not info["gregorian_year"]:
        info["file_year"] = time.strftime("%Y", time.localtime(st.st_mtime))
    sens = security.find_sensitive(text, list(security.PATTERNS)) if text else []
    info["sensitive"] = sorted({k for k, _ in sens})
    try:
        sha = ingest.sha256_file(p) if st.st_size < 300 * 1024 * 1024 else ""
        row = db.conn().execute("SELECT id, title FROM items WHERE sha256=? LIMIT 1", (sha,)).fetchone() if sha else None
        info["in_library"] = {"id": row["id"], "title": row["title"]} if row else None
    except Exception:
        info["in_library"] = None
    if use_ai and text.strip():
        ai = _ai(text)
        junk = {normalize(w) for w in ("سري", "سري للغاية", "محدود", "عادي", "عاجل", "فوري", info["doc_type"] or "-",
                                         "غير محدد", "لا يوجد", "غير مذكور")}
        for k in ("subject", "sender", "recipient"):
            v = (ai.get(k) or "").strip(" .،:")
            if not v or len(v) < 3 or normalize(v) in junk:
                continue
            if _grounded(v, text) and (k != "subject" or not info["subject"]):
                info[k] = v
        if ai.get("summary"):
            info["summary"] = ai["summary"].strip()
        info["keywords"] = [k for k in (ai.get("keywords") or []) if _grounded(k, text)][:8]
        if (ai.get("action") or "").strip():
            info["action"] = ai["action"].strip()
        info["ai"] = bool(ai)
    info["suggested_name"] = suggest_name(info)
    info["suggested_folder"] = info["doc_type"] or info["kind"]
    return info
