"""Forms (النماذج): keep an old transaction exactly as it is and reuse it.

* analyze(): reads a Word document and finds the parts that change from one
  transaction to the next (labelled values, Hijri dates, reference numbers,
  counts, day names and table rows) using fast rules, optionally assisted by
  the model.
* fill(): writes new values into a copy of the original file, run by run, so
  fonts, letterhead, tables and spacing stay exactly as they were.
* extract_values(): pulls the values for a form out of any text, document or
  spreadsheet — rules first (instant and exact), the model only for leftovers.
"""
import copy
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from . import config, db

RANKS = ["فريق أول", "فريق", "لواء", "عميد", "عقيد", "مقدم", "رائد", "نقيب", "ملازم أول", "ملازم",
         "رئيس رقباء", "رقيب أول", "رقيب", "وكيل رقيب", "عريف", "جندي أول", "جندي"]
DAYS = ["السبت", "الأحد", "الاحد", "الإثنين", "الاثنين", "الثلاثاء", "الأربعاء", "الاربعاء", "الخميس", "الجمعة"]
LABELS = ["الاسم الكامل", "الاسم", "الرقم العسكري", "الرقم الوظيفي", "الرقم", "الرتبة", "الوحدة", "الموضوع", "التاريخ",
          "المرفقات", "الهوية الوطنية", "رقم الهوية", "السجل المدني", "التخصص", "رقم الجوال", "الجوال", "الجهة",
          "المرجع", "الدورة", "المدة", "نوع الإجازة", "المكان", "السبب", "الإدارة", "القسم", "المسمى الوظيفي"]
AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_TO_AR = str.maketrans("0123456789", AR_DIGITS)
_TO_EN = str.maketrans(AR_DIGITS + "۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
D = r"[0-9٠-٩]"

SCHEMA = """
CREATE TABLE IF NOT EXISTS forms(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'docx',
  file_path TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '',
  fields TEXT NOT NULL DEFAULT '[]',
  tables TEXT NOT NULL DEFAULT '[]',
  uses INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL,
  updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS form_fills(
  id INTEGER PRIMARY KEY,
  form_id INTEGER NOT NULL,
  values_json TEXT NOT NULL,
  output TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL
);
"""


def _init():
    c = db.conn()
    c.executescript(SCHEMA)
    c.commit()


def _forms_dir() -> Path:
    p = config.DATA_DIR / "forms"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ====================================================================== docx traversal
def _iter_paragraphs(doc):
    """Every paragraph: body, tables (nested), headers and footers."""
    def from_container(cont):
        for p in cont.paragraphs:
            yield p
        for t in getattr(cont, "tables", []):
            for row in t.rows:
                for cell in _row_cells(row):
                    yield from from_container(cell)
    yield from from_container(doc)
    for s in doc.sections:
        for part in (s.header, s.first_page_header, s.even_page_header, s.footer, s.first_page_footer, s.even_page_footer):
            try:
                if part is not None and not part.is_linked_to_previous:
                    yield from from_container(part)
            except Exception:
                continue
    # text boxes (w:txbxContent) used in many official letterheads
    from docx.text.paragraph import Paragraph
    body = doc.element.body
    for txbx in body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}txbxContent"):
        for p in txbx.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            yield Paragraph(p, None)


def doc_text(doc) -> str:
    lines = []
    seen = set()   # holds the elements themselves (ids of freed proxies can be reused)
    for p in _iter_paragraphs(doc):
        if p._p in seen:
            continue
        seen.add(p._p)
        if p.text.strip():
            lines.append(p.text.strip())
    return "\n".join(lines)


def _row_cells(row):
    """Unique cells of a row (merged cells appear once)."""
    out, seen = [], set()
    for c in row.cells:
        if c._tc in seen:
            continue
        seen.add(c._tc)
        out.append(c)
    return out


def _table_cells_text(row):
    return [c.text.strip() for c in _row_cells(row)]


# ====================================================================== field detection
def _ctx_date_label(before: str) -> str:
    b = before[-25:]
    for pat, lab in (("وتاريخ", "تاريخ المرجع"), ("الموافق", "تاريخ اليوم"), ("بتاريخ", "التاريخ"), ("من تاريخ", "تاريخ البداية"),
                     ("إلى تاريخ", "تاريخ النهاية"), ("الى تاريخ", "تاريخ النهاية"), ("من", "تاريخ البداية"),
                     ("إلى", "تاريخ النهاية"), ("الى", "تاريخ النهاية"), ("التاريخ", "التاريخ")):
        if b.rstrip(" (:").endswith(pat):
            return lab
    return "التاريخ"


def detect_fields_in_text(text: str) -> list[dict]:
    """Rule-based detection of the variable values in a document's text."""
    found: list[dict] = []
    have: set[str] = set()

    def add(label, value, kind):
        v = value.strip(" .،,:؛()[]")
        if len(v) < 2 and not re.fullmatch(D + "+", v):
            return
        if not v or v in have:
            return
        have.add(v)
        n = sum(1 for f in found if f["label"] == label or f["label"].startswith(label + " "))
        found.append({"label": label if n == 0 else f"{label} {n + 1}", "value": v, "kind": kind, "keep": True})

    for line in text.splitlines():
        line = line.strip()
        # labelled values: «الاسم : ...», «الرقم: ...»
        for lab in LABELS:
            m = re.match(r"^\**\s*" + lab + r"\s*[:：]\s*(.+?)\s*\**$", line)
            if m and len(m.group(1)) < 120:
                add(lab, m.group(1), "label")
                break
    for m in re.finditer(r"(رقم|برقم)\s*[(\[]?\s*(" + D + r"[0-9٠-٩/\-]{0,20}(?:(?<=[/\-])[ء-ي]{1,3}(?![ء-ي]))?)\s*[)\]]?", text):
        add("رقم المرجع", m.group(2), "number")
    for m in re.finditer(r"(" + D + r"{1,4}\s*/\s*" + D + r"{1,2}\s*/\s*" + D + r"{1,4})\s*(هـ|ه)?", text):
        add(_ctx_date_label(text[:m.start()]), m.group(1), "date")
    for m in re.finditer(r"يوم\s*[(\[]\s*(" + "|".join(DAYS) + r")\s*[)\]]", text):
        add("اليوم", m.group(1), "day")
    for m in re.finditer(r"عدد\s*[(\[]\s*(" + D + r"+)\s*[)\]]", text):
        add("العدد", m.group(1), "count")
    for m in re.finditer(r"(?:لمدة|مدة)\s*[(\[]?\s*(" + D + r"+\s*(?:يوم|أيام|يومًا|يوما|شهر|أشهر|سنة))", text):
        add("المدة", m.group(1), "duration")
    return found


def detect_tables(doc) -> list[dict]:
    out = []
    for ti, t in enumerate(doc.tables):
        if len(t.rows) < 2:
            continue
        head = _table_cells_text(t.rows[0])
        if not any(head) or len(head) < 2:
            continue
        rows = [_table_cells_text(r) for r in t.rows[1:]]
        rows = [r for r in rows if any(x.strip() for x in r)]
        out.append({"index": ti, "headers": head, "sample_rows": rows[:50], "keep": True,
                    "label": "جدول " + (str(ti + 1) if ti else "البيانات")})
    return out


def _ai_suggest(text: str, known: list[str]) -> list[dict]:
    """Ask the model which other phrases change between transactions (values must be verbatim)."""
    from . import llm
    if llm.status()["status"] != "ready":
        return []
    schema = {"type": "object", "properties": {"fields": {"type": "array", "maxItems": 15, "items": {
        "type": "object", "properties": {"label": {"type": "string"}, "value": {"type": "string"}},
        "required": ["label", "value"]}}}, "required": ["fields"]}
    msgs = [{"role": "system", "content":
             "أنت محلل نماذج معاملات رسمية. حدّد الأجزاء المتغيرة من معاملة لأخرى (أسماء الأشخاص، الأرقام، التواريخ، الجهات، الموضوع، "
             "الوقائع) وانسخ كل قيمة حرفيًا كما وردت في النص. لا تضع العبارات الثابتة مثل البسملة والتحية والختام."},
            {"role": "user", "content": "النص:\n" + text[:3500] + "\n\nقيم معروفة مسبقًا (لا تكررها): " + "، ".join(known[:30])}]
    try:
        data = llm.complete_json(msgs, schema, max_tokens=700)
    except Exception:
        return []
    out = []
    for f in data.get("fields", []):
        v = (f.get("value") or "").strip()
        if len(v) >= 3 and v in text and v not in known:
            out.append({"label": (f.get("label") or "حقل").strip()[:40], "value": v, "kind": "ai", "keep": True})
    return out


def analyze(path: str | Path, use_ai: bool = True) -> dict:
    import docx
    doc = docx.Document(str(path))
    text = doc_text(doc)
    fields = detect_fields_in_text(text)
    tables = detect_tables(doc)
    # values that live inside detected tables are handled as table rows, not single fields
    in_tables = {c for t in tables for r in t["sample_rows"] for c in r if c}
    fields = [f for f in fields if f["value"] not in in_tables]
    if use_ai:
        fields += _ai_suggest(text, [f["value"] for f in fields] + list(in_tables))
    for f in fields:
        f["count"] = text.count(f["value"])
    return {"text": text, "fields": fields, "tables": tables}


# ====================================================================== conversions (.doc / .pdf / images)
def to_docx(src: Path) -> tuple[Path, str]:
    """Returns (docx_path, how). Uses Microsoft Word when available for .doc/.rtf/.pdf."""
    ext = src.suffix.lower()
    dest = _forms_dir() / (uuid.uuid4().hex[:12] + ".docx")
    if ext == ".docx":
        shutil.copy2(src, dest)
        return dest, "docx"
    if ext in (".doc", ".rtf", ".odt", ".pdf", ".dotx", ".dot"):
        from . import winsys
        try:
            winsys.word_convert(str(src), str(dest), "docx")
            if dest.is_file():
                return dest, "word"
        except Exception as e:
            if ext != ".pdf":
                raise RuntimeError("تحويل هذا الملف يحتاج برنامج Microsoft Word على الجهاز: %s" % e)
    # PDFs without Word and images: rebuild the text into a clean document (format approximated)
    from . import ingest, office
    text, _ = ingest.extract(src)
    if not text.strip():
        raise RuntimeError("لم يُستخرج نص من الملف. للمستندات الممسوحة ثبّت حزمة التعرف على النص العربي.")
    out = office.make_docx("نموذج", text, with_title=False)
    shutil.move(str(out), dest)
    return dest, "text"


# ====================================================================== storage
def save_form(name: str, file_path: str, text: str, fields: list, tables: list, category: str = "",
              source: str = "docx", fid: int | None = None) -> int:
    _init()
    c = db.conn()
    now = time.time()
    if fid:
        c.execute("UPDATE forms SET name=?,category=?,fields=?,tables=?,updated=? WHERE id=?",
                  (name, category, json.dumps(fields, ensure_ascii=False), json.dumps(tables, ensure_ascii=False), now, fid))
    else:
        fid = c.execute("INSERT INTO forms(name,category,source,file_path,text,fields,tables,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
                        (name, category, source, file_path, text, json.dumps(fields, ensure_ascii=False),
                         json.dumps(tables, ensure_ascii=False), now, now)).lastrowid
    c.commit()
    return fid


def list_forms() -> list[dict]:
    _init()
    out = []
    for r in db.conn().execute("SELECT id,name,category,source,uses,updated,fields,tables FROM forms ORDER BY uses DESC, updated DESC"):
        d = dict(r)
        d["nfields"] = len([f for f in json.loads(d.pop("fields")) if f.get("keep", True)])
        d["ntables"] = len([t for t in json.loads(d.pop("tables")) if t.get("keep", True)])
        out.append(d)
    return out


def get_form(fid: int) -> dict | None:
    _init()
    r = db.conn().execute("SELECT * FROM forms WHERE id=?", (fid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["fields"] = json.loads(d["fields"])
    d["tables"] = json.loads(d["tables"])
    d["history"] = field_history(fid)
    return d


def delete_form(fid: int) -> None:
    f = get_form(fid)
    c = db.conn()
    c.execute("DELETE FROM forms WHERE id=?", (fid,))
    c.execute("DELETE FROM form_fills WHERE form_id=?", (fid,))
    c.commit()
    if f and f["file_path"] and Path(f["file_path"]).is_file():
        try:
            Path(f["file_path"]).unlink()
        except OSError:
            pass


def field_history(fid: int, limit: int = 30) -> dict:
    """Previously used values per field (newest first) — offered as suggestions."""
    hist: dict[str, list[str]] = {}
    for r in db.conn().execute("SELECT values_json FROM form_fills WHERE form_id=? ORDER BY id DESC LIMIT ?", (fid, limit)):
        vals = json.loads(r["values_json"]).get("fields", {})
        for k, v in vals.items():
            v = str(v).strip()
            if v and v not in hist.setdefault(k, []):
                hist[k].append(v)
    return hist


# ====================================================================== filling (format preserving)
def _same_digits(sample: str, new: str) -> str:
    """Write numbers with the same digit style as the original document."""
    if any(ch in AR_DIGITS for ch in sample):
        return new.translate(_TO_AR)
    return new


def _replace_in_paragraph(p, old: str, new: str) -> int:
    """Replace text that may be split across several runs, keeping the first run's formatting."""
    count = 0
    while True:
        runs = p.runs
        full = "".join(r.text for r in runs)
        idx = full.find(old)
        if idx < 0 or not runs:
            return count
        # map character positions to runs
        pos = 0
        start_run = end_run = None
        start_off = end_off = 0
        for i, r in enumerate(runs):
            ln = len(r.text)
            if start_run is None and idx < pos + ln:
                start_run, start_off = i, idx - pos
            if start_run is not None and idx + len(old) <= pos + ln:
                end_run, end_off = i, idx + len(old) - pos
                break
            pos += ln
        if start_run is None or end_run is None:
            return count
        if start_run == end_run:
            r = runs[start_run]
            r.text = r.text[:start_off] + new + r.text[end_off:]
        else:
            first = runs[start_run]
            first.text = first.text[:start_off] + new
            for i in range(start_run + 1, end_run):
                runs[i].text = ""
            last = runs[end_run]
            last.text = last.text[end_off:]
        count += 1
        if new and old in new:   # avoid endless loops when the new value contains the old one
            return count


def _set_cell_text(cell, value: str):
    paras = cell.paragraphs
    if not paras:
        cell.text = value
        return
    p = paras[0]
    if p.runs:
        p.runs[0].text = value
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(value)
    for extra in paras[1:]:
        extra._p.getparent().remove(extra._p)


def _fill_table(t, rows: list[list[str]], sample_first: list[str]):
    """Keep the header row, use the first data row as the row template, write all rows."""
    if len(t.rows) < 2:
        return
    tmpl = t.rows[1]._tr
    for r in list(t.rows[1:]):
        r._tr.getparent().remove(r._tr)
    for vals in rows:
        tr = copy.deepcopy(tmpl)
        t._tbl.append(tr)
        cells = _row_cells(t.rows[-1])
        for j, c in enumerate(cells):
            v = str(vals[j]) if j < len(vals) else ""
            sample = sample_first[j] if j < len(sample_first) else ""
            _set_cell_text(c, _same_digits(sample or c.text, v))


def fill(fid: int, values: dict, tables: dict | None = None, title: str = "") -> Path:
    import docx
    form = get_form(fid)
    if not form:
        raise ValueError("النموذج غير موجود.")
    doc = docx.Document(form["file_path"])
    fields = [f for f in form["fields"] if f.get("keep", True)]
    # longest sample first, so «1447/12/23» is not broken by a shorter «12»
    for f in sorted(fields, key=lambda x: -len(x["value"])):
        new = values.get(f["label"])
        if new is None:
            continue
        new = _same_digits(f["value"], str(new))
        for p in _iter_paragraphs(doc):
            if f["value"] in p.text:
                _replace_in_paragraph(p, f["value"], new)
    for tdef in form["tables"]:
        if not tdef.get("keep", True):
            continue
        rows = (tables or {}).get(str(tdef["index"]))
        if rows is None or tdef["index"] >= len(doc.tables):
            continue
        rows = [r for r in rows if any(str(x).strip() for x in r)]
        _fill_table(doc.tables[tdef["index"]], rows, tdef["sample_rows"][0] if tdef["sample_rows"] else [])
    config.ensure_dirs()
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", title or form["name"]).strip()[:70] or "معاملة"
    out = config.OUTPUT_DIR / f"{safe}.docx"
    if out.exists():
        out = config.OUTPUT_DIR / f"{safe} {time.strftime('%Y%m%d-%H%M%S')}.docx"
    doc.save(str(out))
    c = db.conn()
    c.execute("INSERT INTO form_fills(form_id,values_json,output,created) VALUES(?,?,?,?)",
              (fid, json.dumps({"fields": values, "tables": tables or {}}, ensure_ascii=False), str(out), time.time()))
    c.execute("UPDATE forms SET uses=uses+1, updated=? WHERE id=?", (time.time(), fid))
    c.commit()
    return out


# ====================================================================== extraction (rules first)
def _norm_head(s: str) -> str:
    from .textnorm import normalize
    return re.sub(r"\s+", "", normalize(s).replace("ال", ""))


def map_columns(src_headers: list[str], dst_headers: list[str]) -> dict[int, int]:
    """dst column -> src column by header similarity (exact, contains, synonyms)."""
    syn = {"رقم": ["رقمعسكري", "رقموظيفي", "رقم"], "اسم": ["اسم", "اسمكامل", "اسمثلاثي"], "عدد": ["عدد", "م", "مسلسل", "تسلسل"],
           "هويهوطنيه": ["هويه", "سجلمدني", "رقمهويه", "هويهوطنيه"], "وحده": ["وحده", "جهه"]}
    src = [_norm_head(h) for h in src_headers]
    out = {}
    for j, h in enumerate(dst_headers):
        d = _norm_head(h)
        best = None
        for i, s in enumerate(src):
            if i in out.values():
                continue
            if s == d:
                best = i
                break
            if best is None and s and d and (s in d or d in s):
                best = i
            for k, alts in syn.items():
                if best is None and d in alts and s in alts:
                    best = i
        if best is not None:
            out[j] = best
    return out


def tables_from_file(path: Path) -> list[dict]:
    """Tables (headers + rows) from Word, Excel, CSV or text PDFs — read directly, no model."""
    ext = path.suffix.lower()
    out = []
    if ext == ".docx":
        import docx
        d = docx.Document(str(path))
        for t in d.tables:
            if len(t.rows) >= 2:
                out.append({"headers": _table_cells_text(t.rows[0]), "rows": [_table_cells_text(r) for r in t.rows[1:]]})
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows = [["" if v is None else str(v).strip() for v in r] for r in ws.iter_rows(values_only=True)]
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2:
                # header = first row with at least two non-empty cells
                hi = next((i for i, r in enumerate(rows) if sum(1 for x in r if x) >= 2), 0)
                out.append({"headers": rows[hi], "rows": rows[hi + 1:]})
        wb.close()
    elif ext == ".csv":
        import csv
        raw = path.read_bytes()
        txt = raw.decode("utf-8-sig", "replace")
        rows = [r for r in csv.reader(txt.splitlines()) if any(x.strip() for x in r)]
        if len(rows) >= 2:
            out.append({"headers": rows[0], "rows": rows[1:]})
    elif ext == ".pdf":
        import pymupdf
        with pymupdf.open(str(path)) as doc:
            for page in doc:
                try:
                    for tb in page.find_tables().tables:
                        data = [[(c or "").strip() for c in r] for r in tb.extract()]
                        data = [r for r in data if any(r)]
                        if len(data) >= 2:
                            out.append({"headers": data[0], "rows": data[1:]})
                except Exception:
                    continue
    return out


def rows_for_columns(path: Path, columns: list[str]) -> tuple[list[dict], dict]:
    """All rows from the file's tables mapped onto the given columns (index/serial columns ignored)."""
    result, info = [], {"tables": 0, "mapped": {}}
    for t in tables_from_file(path):
        mp = map_columns(t["headers"], columns)
        if len(mp) < max(1, min(2, len(columns))):
            continue
        info["tables"] += 1
        info["mapped"] = {columns[j]: t["headers"][i] for j, i in mp.items()}
        for r in t["rows"]:
            row = {c: (r[mp[j]].strip() if j in mp and mp[j] < len(r) else "") for j, c in enumerate(columns)}
            if any(row.values()):
                result.append(row)
    return result, info


def extract_values(fid: int, text: str = "", file_path: str = "", use_ai: bool = True) -> dict:
    """Values for a form's fields and tables from free text or a file (rules, then the model for gaps)."""
    form = get_form(fid)
    if not form:
        raise ValueError("النموذج غير موجود.")
    fields = [f for f in form["fields"] if f.get("keep", True)]
    tables_out: dict[str, list[list[str]]] = {}
    if file_path:
        p = Path(file_path)
        for tdef in form["tables"]:
            if tdef.get("keep", True):
                rows, _ = rows_for_columns(p, tdef["headers"])
                if rows:
                    tables_out[str(tdef["index"])] = [[r.get(h, "") for h in tdef["headers"]] for r in rows]
        if not text:
            from . import ingest
            text, _ = ingest.extract(p)
    values: dict[str, str] = {}
    found = detect_fields_in_text(text)
    by_label = {}
    for f in found:
        by_label.setdefault(re.sub(r"\s+\d+$", "", f["label"]), []).append(f["value"])
    for f in fields:
        base = re.sub(r"\s+\d+$", "", f["label"])
        cand = by_label.get(base) or by_label.get(f["label"])
        if cand:
            values[f["label"]] = cand.pop(0)
    missing = [f["label"] for f in fields if f["label"] not in values]
    if missing and use_ai and text.strip():
        from . import llm
        if llm.status()["status"] in ("ready", "starting"):
            schema = {"type": "object", "properties": {m: {"type": "string"} for m in missing}, "required": missing}
            msgs = [{"role": "system", "content": "استخرج القيم المطلوبة من النص حرفيًا كما وردت دون تخمين. إن لم توجد القيمة فاتركها فارغة."},
                    {"role": "user", "content": "الحقول: " + "، ".join(missing) + "\n\nالنص:\n" + text[:6000]}]
            try:
                data = llm.complete_json(msgs, schema, max_tokens=500)
                for m in missing:
                    v = str(data.get(m, "") or "").strip()
                    if v and (v in text or len(v) <= 4 or v.translate(_TO_EN) in text.translate(_TO_EN)):
                        values[m] = v
            except Exception:
                pass
    return {"fields": values, "tables": tables_out}
