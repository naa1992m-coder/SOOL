"""Generate Word, PowerPoint and Excel files with proper Arabic right-to-left layout."""
import datetime
import re
import time
from pathlib import Path

from . import config, db

FONT = "Arial"
_DIGITS = {"arabic": False}
_AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _use_settings_digits():
    _DIGITS["arabic"] = bool(db.get_setting("arabic_digits", False))


def digits(text: str) -> str:
    return text.translate(_AR_DIGITS) if _DIGITS["arabic"] else text


ARABIC_RE = re.compile(r"[؀-ۿ]")


def _out_path(title: str, ext: str) -> Path:
    config.ensure_dirs()
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", title).strip()[:70] or "مستند"
    p = config.OUTPUT_DIR / f"{safe}{ext}"
    if p.exists():
        p = config.OUTPUT_DIR / f"{safe} {time.strftime('%Y%m%d-%H%M%S')}{ext}"
    return p


def _hex(color: str, default: str = "1F4E79") -> str:
    c = (color or "").lstrip("#")
    return c if re.fullmatch(r"[0-9a-fA-F]{6}", c) else default


# ------------------------------------------------------------------ markdown-lite parsing
def parse_blocks(text: str) -> list[tuple]:
    """Returns blocks: ('h', level, text) | ('p', text) | ('li', text, ordered) | ('table', rows) | ('hr',)."""
    blocks: list[tuple] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    para: list[str] = []

    def flush():
        if para:
            blocks.append(("p", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if not s:
            flush()
            i += 1
            continue
        if s.startswith("|") and s.count("|") >= 2:
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                blocks.append(("table", rows))
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            flush()
            blocks.append(("h", len(m.group(1)), m.group(2).strip()))
        elif re.match(r"^([-*•▪]|\d+[.)]|[٠-٩]+[.)])\s+", s):
            flush()
            ordered = bool(re.match(r"^(\d+|[٠-٩]+)[.)]", s))
            # keep the number of ordered items so documents show "1." "2." as written
            blocks.append(("li", s if ordered else re.sub(r"^[-*•▪]\s+", "", s), ordered))
        elif re.fullmatch(r"-{3,}|_{3,}|\*{3,}", s):
            flush()
            blocks.append(("hr",))
        else:
            para.append(s)
        i += 1
    flush()
    return blocks


def _runs(text: str) -> list[tuple[str, bool]]:
    parts = re.split(r"(\*\*[^*]+\*\*)", text)
    out = []
    for p in parts:
        if p.startswith("**") and p.endswith("**") and len(p) > 4:
            out.append((p[2:-2], True))
        elif p:
            out.append((p, False))
    return out


# ------------------------------------------------------------------ Word
def _rtl_paragraph(p, align="right"):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    pPr = p._p.get_or_add_pPr()
    if pPr.find(qn("w:bidi")) is None:
        bidi = OxmlElement("w:bidi")
        bidi.set(qn("w:val"), "1")
        pPr.insert(0, bidi)
    # In a bidi (RTL) paragraph Word and LibreOffice read jc=left/right as start/end,
    # so a visually right-aligned Arabic line needs LEFT and a visually left-aligned one RIGHT.
    p.alignment = {"right": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                   "left": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}[align]


def _rtl_run(run, size=14, bold=False, color=None):
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor
    if _DIGITS["arabic"] and run.text:
        run.text = digits(run.text)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = FONT
    if color:
        run.font.color.rgb = RGBColor.from_string(_hex(color))
    rPr = run._r.get_or_add_rPr()
    fonts = rPr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rPr.insert(0, fonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(a), FONT)
    rtl = OxmlElement("w:rtl")
    rtl.set(qn("w:val"), "1")
    rPr.append(rtl)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(int(size * 2)))
    rPr.append(szcs)
    if bold:
        bcs = OxmlElement("w:bCs")
        rPr.append(bcs)


def _add_par(doc, text, size=14, bold=False, align="right", color=None, space_after=6):
    from docx.shared import Pt
    p = doc.add_paragraph()
    _rtl_paragraph(p, align)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.4
    for t, b in _runs(text):
        _rtl_run(p.add_run(t), size=size, bold=bold or b, color=color)
    return p


def _rtl_table(table):
    from docx.oxml import OxmlElement
    tblPr = table._tbl.tblPr
    bidi = OxmlElement("w:bidiVisual")
    tblPr.append(bidi)


def _new_document(margins_cm=2.2):
    import docx
    from docx.shared import Cm
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    d = docx.Document()
    for s in d.sections:
        s.top_margin = s.bottom_margin = Cm(margins_cm)
        s.left_margin = s.right_margin = Cm(margins_cm)
        sectPr = s._sectPr
        b = OxmlElement("w:bidi")
        sectPr.append(b)
    st = d.styles["Normal"]
    st.font.name = FONT
    rpr = st.element.get_or_add_rPr()
    f = rpr.find(qn("w:rFonts"))
    if f is None:
        f = OxmlElement("w:rFonts")
        rpr.append(f)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        f.set(qn(a), FONT)
    return d


def _write_blocks(d, blocks, accent="1F4E79", base_size=14):
    from docx.shared import Pt
    for b in blocks:
        if b[0] == "h":
            size = {1: 20, 2: 17, 3: 15}.get(b[1], 14)
            _add_par(d, b[2], size=size, bold=True, color=accent, space_after=8)
        elif b[0] == "p":
            _add_par(d, b[1], size=base_size, align="justify" if len(b[1]) > 120 else "right")
        elif b[0] == "li":
            p = _add_par(d, ("• " if not b[2] else "") + b[1], size=base_size)
            p.paragraph_format.right_indent = Pt(18)
        elif b[0] == "hr":
            _add_par(d, "—" * 30, size=10, align="center", color="999999")
        elif b[0] == "table":
            rows = b[1]
            ncol = max(len(r) for r in rows)
            t = d.add_table(rows=len(rows), cols=ncol)
            t.style = "Table Grid"
            _rtl_table(t)
            for ri, r in enumerate(rows):
                for ci in range(ncol):
                    cell = t.cell(ri, ci)
                    cell.text = ""
                    p = cell.paragraphs[0]
                    _rtl_paragraph(p, "center" if ri == 0 else "right")
                    _rtl_run(p.add_run(r[ci] if ci < len(r) else ""), size=base_size - 2, bold=ri == 0)
            d.add_paragraph()


def make_docx(title: str, text: str, accent: str = "1F4E79", with_title: bool = True) -> Path:
    _use_settings_digits()
    d = _new_document()
    if with_title and title:
        _add_par(d, title, size=22, bold=True, align="center", color=accent, space_after=14)
    _write_blocks(d, parse_blocks(text), accent=_hex(accent))
    out = _out_path(title, ".docx")
    d.save(str(out))
    return out


def _no_borders(table):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)


def _shade(cell, hex_color="BFBFBF"):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _cell_lines(cell, lines, align="center", size=12, bold=True, color=None, first_bigger=False):
    cell.text = ""
    for i, line in enumerate(lines):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        _rtl_paragraph(p, align)
        p.paragraph_format.space_after = 0
        _rtl_run(p.add_run(line), size=(size + 1 if (first_bigger and i == 0) else size), bold=bold, color=color)


def _letterhead(d, s, classification, ref, date, attachments, subject=""):
    """Right: chain of command / org; centre: emblem + «classification / priority»; left: number, date, attachments, subject."""
    from docx.shared import Cm
    military = s.get("correspondence_style") == "military"
    sec = d.sections[0]
    sec.top_margin = Cm(1.0)
    sec.header_distance = Cm(0.5)
    header = sec.header
    header.paragraphs[0].text = ""
    t = header.add_table(rows=1, cols=3, width=Cm(18))
    _rtl_table(t)
    _no_borders(t)
    right, mid, left = t.cell(0, 0), t.cell(0, 1), t.cell(0, 2)
    lines = [x.strip() for x in (s.get("letterhead") or "").splitlines() if x.strip()]
    if not lines:
        lines = [x for x in (s.get("org_name"), s.get("org_unit")) if x] or ["[اسم الجهة]"]
    _cell_lines(right, lines, align="center", size=11 if len(lines) > 3 else 13, bold=True,
                color="1E3A1E" if military else "1F4E79")
    mid.text = ""
    logo = config.ORG_LOGO if (s.get("logo_in_letters", True) and config.ORG_LOGO.is_file()) else None
    mp = mid.paragraphs[0]
    _rtl_paragraph(mp, "center")
    if logo:
        mp.add_run().add_picture(str(logo), height=Cm(2.7))
    cls = (classification or "عادي").strip()
    pr = (s.get("priority") or "").strip()
    stamp = f"{cls} / {pr}" if (military and pr) else cls
    if stamp and (military or cls != "عادي"):
        p2 = mid.add_paragraph()
        _rtl_paragraph(p2, "center")
        _rtl_run(p2.add_run(stamp), size=11, bold=True, color="B00020" if cls not in ("عادي", "") else "333333")
    left_lines = [f"الرقم: {ref or '..........'}", f"التاريخ: {date}", f"المرفقات: {attachments or '—'}"]
    _cell_lines(left, left_lines, align="right", size=11, bold=True, color="333333")
    if subject:
        p3 = left.add_paragraph()
        _rtl_paragraph(p3, "right")
        p3.paragraph_format.space_before = Cm(0.3)
        _rtl_run(p3.add_run("الموضوع: " + subject), size=11.5, bold=True)
    line = header.add_paragraph()
    _rtl_paragraph(line, "center")
    _rtl_run(line.add_run("_" * 80), size=8, color="1E3A1E" if military else "1F4E79")


def _signature_block(d, rank, name, title, side="left"):
    """Rank / name / position, centred inside the left (or right) half of the page."""
    from docx.shared import Cm
    lines = [x for x in (rank, name, title) if (x or "").strip()]
    if not lines:
        return
    d.add_paragraph()
    t = d.add_table(rows=1, cols=2)
    _rtl_table(t)
    _no_borders(t)
    cell = t.cell(0, 1 if side == "left" else 0)
    _cell_lines(cell, lines, align="center", size=13, bold=True)
    for c in t.columns:
        for cc in c.cells:
            cc.width = Cm(9)


def _person_table(d, fields):
    cols = [("الرتبة", "الرتبة"), ("الرقم", "الرقم"), ("التخصص", "التخصص"), ("الاسم", "الاسم"), ("الوحدة", "الوحدة")]
    cols = [c for c in cols if str(fields.get(c[1], "")).strip()]
    if not cols:
        return
    t = d.add_table(rows=2, cols=len(cols))
    t.style = "Table Grid"
    _rtl_table(t)
    for j, (label, key) in enumerate(cols):
        _shade(t.cell(0, j), "D9D9D9")
        _cell_lines(t.cell(0, j), [label], size=12)
        _cell_lines(t.cell(1, j), [str(fields.get(key, ""))], size=12, bold=False)
    nid = str(fields.get("الهوية الوطنية", "")).strip()
    if nid:
        r = t.add_row()
        a = r.cells[0]
        _shade(a, "D9D9D9")
        _cell_lines(a, ["الهوية الوطنية"], size=12)
        b = r.cells[1].merge(r.cells[len(cols) - 1]) if len(cols) > 2 else r.cells[1]
        _cell_lines(b, [nid], size=13, bold=True)
    d.add_paragraph()


def make_letter_docx(title: str, text: str, ref: str = "", date: str = "", attachments: str = "",
                     classification: str = "", fields: dict | None = None, doc_type: str = "letter", cc: str = "") -> Path:
    """Official letter: letterhead (with emblem), optional person table, body, signature and «نسخة إلى»."""
    _use_settings_digits()
    s = db.all_settings()
    fields = fields or {}
    military = s.get("correspondence_style") == "military"
    classification = (classification or s.get("classification") or "").strip()
    d = _new_document(margins_cm=2.0)
    today = date or datetime.date.today().strftime("%Y/%m/%d")
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    # the subject goes into the letterhead when the letter has one
    subject = str(fields.get("الموضوع", "")).strip()
    for i, ln in enumerate(lines):
        m = re.match(r"^\**\s*(الموضوع|موضوع)\s*[:：]\s*(.+?)\**$", ln)
        if m:
            subject = subject or m.group(2).strip(" .*")
            lines[i] = ""
            break
    _letterhead(d, s, classification, ref, today, attachments, subject)
    if doc_type == "letter_table":
        _person_table(d, fields)

    closing = re.compile(r"^(وتقبلوا|وتقبّلوا|والله يحفظكم|والله الموفق|وفقكم الله|مع خالص|ودمتم|وتفضلوا|انتهى)")
    sig_start = None
    for i, ln in enumerate(lines):
        if closing.match(ln):
            sig_start = i + 1
    first_text = next((i for i, ln in enumerate(lines) if ln), None)
    for i, ln in enumerate(lines):
        if not ln:
            continue
        clean = re.sub(r"^\*\*(.+)\*\*$", r"\1", ln)
        if i == first_text and re.match(r"^(سعادة|معالي|صاحب|فضيلة|إلى|الى|المكرم|حضرة)", clean):
            _add_par(d, clean, size=15, bold=True, align="center", space_after=8)
        elif re.match(r"^(السلام عليكم|وبعد|تحية طيبة)", clean):
            _add_par(d, clean, size=14, bold=True)
        elif closing.match(clean):
            _add_par(d, clean, size=14, bold=True, align="center", space_after=14)
        elif sig_start is not None and i >= sig_start:
            _add_par(d, clean, size=13, bold=True, align="left", space_after=2)
        elif clean.startswith("|"):
            j = i
            rows = []
            while j < len(lines) and lines[j].startswith("|"):
                rows.append(lines[j])
                lines[j] = ""
                j += 1
            _write_blocks(d, parse_blocks("\n".join(rows)), accent="1F4E79")
        else:
            p = _add_par(d, clean, size=14, bold=military, align="justify" if len(clean) > 90 else "right")
            p.paragraph_format.line_spacing = 1.6

    signer = (s.get("signer_name") or "").strip()
    if s.get("signer_block", True) and signer and signer not in text:
        _signature_block(d, s.get("signer_rank", ""), signer, s.get("signer_title", ""))
    cc = (cc or str(fields.get("نسخة إلى", ""))).strip()
    if cc:
        d.add_paragraph()
        _add_par(d, "نسخة إلى:", size=12, bold=True, space_after=2)
        for line in [x.strip(" -•") for x in re.split(r"[\n،;]+", cc) if x.strip(" -•")]:
            _add_par(d, line, size=12, bold=True, space_after=0)

    sec = d.sections[0]
    footer = sec.footer.paragraphs[0]
    _rtl_paragraph(footer, "center")
    foot = " — ".join(x for x in (s.get("org_name"), s.get("city")) if x)
    if classification and classification != "عادي":
        foot = classification + ("   |   " + foot if foot else "")
    if foot:
        _rtl_run(footer.add_run(foot), size=9, color="777777")
    out = _out_path(title or "خطاب", ".docx")
    d.save(str(out))
    return out


def make_record_docx(title: str, fields: dict, body: str, date: str = "") -> Path:
    """محضر: basmala, subject, the person's details, the record text and two signatures."""
    from docx.shared import Cm, Pt
    _use_settings_digits()
    d = _new_document(margins_cm=2.2)
    _add_par(d, "بسم الله الرحمن الرحيم", size=15, bold=True, align="center", space_after=14)
    t = d.add_table(rows=1, cols=2)
    _rtl_table(t)
    _no_borders(t)
    _cell_lines(t.cell(0, 0), ["الموضوع: " + (title or "محضر")], align="right", size=14)
    date = date or str(fields.get("التاريخ (هجري)", "")).strip()
    _cell_lines(t.cell(0, 1), [date + ("هـ" if date and not date.endswith("هـ") and re.search(r"14\d\d", date) else "")] if date else [""],
                align="left", size=13)
    d.add_paragraph()
    for key in ("الاسم", "الرقم", "الرتبة", "الوحدة"):
        val = str(fields.get(key, "")).strip()
        if val:
            p = _add_par(d, f"**{key} :** {val}", size=14, space_after=10)
    d.add_paragraph()
    body = re.sub(r"^\s*(الموضوع|موضوع)\s*[:：].*$", "", body.strip(), flags=re.M).strip()
    for para in [x.strip() for x in body.split("\n") if x.strip()]:
        p = _add_par(d, para, size=14, bold=True, align="justify")
        p.paragraph_format.line_spacing = 1.9
        p.paragraph_format.first_line_indent = Cm(0)
    for _ in range(3):
        d.add_paragraph()
    sig = d.add_table(rows=1, cols=2)
    _rtl_table(sig)
    _no_borders(sig)
    writer = [str(fields.get("كاتب المحضر (الرتبة)", "")).strip(), str(fields.get("كاتب المحضر (الاسم)", "")).strip(), "كاتب المحضر"]
    approver = [str(fields.get("المعتمد (الرتبة)", "")).strip(), str(fields.get("المعتمد (الاسم)", "")).strip(),
                str(fields.get("المعتمد (المنصب)", "")).strip()]
    _cell_lines(sig.cell(0, 0), [x for x in writer if x] if writer[1] else [], align="center", size=13)
    _cell_lines(sig.cell(0, 1), [x for x in approver if x], align="center", size=13)
    for row in sig.rows:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(8)
    out = _out_path(title + " - " + str(fields.get("الاسم", "")).strip(), ".docx")
    d.save(str(out))
    return out


def make_list_docx(title: str, columns: list[str], rows: list[list], add_index: bool = True,
                   signer: tuple | None = None, landscape: bool | None = None) -> Path:
    """كشف: centred title, a bordered table with grey header and a numbered first column, then the signature."""
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm
    _use_settings_digits()
    s = db.all_settings()
    d = _new_document(margins_cm=1.6)
    cols = (["العدد"] if add_index else []) + list(columns)
    if landscape is None:
        landscape = len(cols) > 6
    if landscape:
        sec = d.sections[0]
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = sec.page_height, sec.page_width
    _add_par(d, title, size=16, bold=True, align="center", space_after=12)
    t = d.add_table(rows=1, cols=len(cols))
    t.style = "Table Grid"
    _rtl_table(t)
    for j, c in enumerate(cols):
        _shade(t.cell(0, j), "BFBFBF")
        _cell_lines(t.cell(0, j), [c], size=12)
    for i, r in enumerate(rows, 1):
        cells = t.add_row().cells
        vals = ([str(i)] if add_index else []) + [str(v) for v in r]
        for j in range(len(cols)):
            _cell_lines(cells[j], [vals[j] if j < len(vals) else ""], size=12, bold=True)
    if add_index:
        for c in t.columns[0].cells:
            c.width = Cm(1.4)
    rank, name, title_ = signer or (s.get("signer_rank", ""), s.get("signer_name", ""), s.get("signer_title", ""))
    if (name or "").strip():
        d.add_paragraph()
        _add_par(d, rank or "", size=14, bold=True, align="center", space_after=4)
        _add_par(d, name, size=14, bold=True, align="center", space_after=4)
        _add_par(d, title_ or "", size=14, bold=True, align="center", space_after=4)
    out = _out_path(title or "كشف", ".docx")
    d.save(str(out))
    return out


# ------------------------------------------------------------------ PowerPoint
def _pptx_rtl(paragraph, align="right"):
    from pptx.enum.text import PP_ALIGN
    paragraph.alignment = {"right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER, "left": PP_ALIGN.LEFT}[align]
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("rtl", "1")
    pPr.set("algn", {"right": "r", "center": "ctr", "left": "l"}[align])


def _pptx_run(paragraph, text, size, bold=False, color="FFFFFF", font="Segoe UI"):
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = font
    run.font.color.rgb = RGBColor.from_string(_hex(color))
    rPr = run._r.get_or_add_rPr()
    rPr.set("lang", "ar-SA")
    for tag in ("a:cs",):
        from pptx.oxml.ns import qn
        from lxml import etree
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", font)
    return run


def make_pptx(deck: dict, accent: str = "1F4E79", accent2: str = "2E8B9A") -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Emu, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    W, H = prs.slide_width, prs.slide_height
    blank = prs.slide_layouts[6]
    a1, a2 = _hex(accent), _hex(accent2, "2E8B9A")

    def rect(slide, x, y, w, h, color, shape=MSO_SHAPE.RECTANGLE):
        s = slide.shapes.add_shape(shape, x, y, w, h)
        s.fill.solid()
        s.fill.fore_color.rgb = RGBColor.from_string(color)
        s.line.fill.background()
        s.shadow.inherit = False
        return s

    def textbox(slide, x, y, w, h, lines, size, bold=False, color="FFFFFF", align="right", bullets=False):
        tb = slide.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            _pptx_rtl(p, align)
            if bullets:
                p.space_after = Pt(10)
                _pptx_run(p, "◂  ", size, bold=True, color=a2)
            _pptx_run(p, line, size, bold=bold, color=color)
        return tb

    # title slide
    s = prs.slides.add_slide(blank)
    rect(s, 0, 0, W, H, a1)
    rect(s, 0, int(H * 0.72), W, int(H * 0.28), a2)
    rect(s, int(W * 0.08), int(H * 0.30), int(W * 0.84), Emu(38000), "FFFFFF")
    textbox(s, int(W * 0.08), int(H * 0.12), int(W * 0.84), int(H * 0.18), [deck.get("title") or "عرض تقديمي"], 40, bold=True)
    sub = deck.get("subtitle") or db.get_setting("org_name", "") or ""
    if sub:
        textbox(s, int(W * 0.08), int(H * 0.34), int(W * 0.84), int(H * 0.15), [sub], 22, color="E8EEF5")
    textbox(s, int(W * 0.08), int(H * 0.78), int(W * 0.84), int(H * 0.1), [datetime.date.today().strftime("%Y/%m/%d")], 16, color="FFFFFF")

    slides = deck.get("slides") or []
    for n, sl in enumerate(slides, 1):
        s = prs.slides.add_slide(blank)
        rect(s, 0, 0, W, H, "F7F9FC")
        rect(s, 0, 0, W, int(H * 0.17), a1)
        rect(s, int(W * 0.985), int(H * 0.17), int(W * 0.015), int(H * 0.83), a2)
        textbox(s, int(W * 0.05), int(H * 0.035), int(W * 0.9), int(H * 0.12), [sl.get("title", "")], 30, bold=True)
        bullets = [b for b in (sl.get("bullets") or []) if str(b).strip()][:7]
        size = 22 if len(bullets) <= 4 else 19
        textbox(s, int(W * 0.06), int(H * 0.24), int(W * 0.88), int(H * 0.66), bullets, size, color="1E2A38", bullets=True)
        textbox(s, int(W * 0.03), int(H * 0.92), int(W * 0.1), int(H * 0.06), [f"{n + 1}"], 12, color="7A8899", align="left")
        if sl.get("notes"):
            s.notes_slide.notes_text_frame.text = sl["notes"]
    out = _out_path(deck.get("title") or "عرض تقديمي", ".pptx")
    prs.save(str(out))
    return out


def deck_from_markdown(title: str, text: str) -> dict:
    """Builds a deck without the model: each heading becomes a slide."""
    slides, cur = [], None
    for b in parse_blocks(text):
        if b[0] == "h":
            cur = {"title": b[2], "bullets": []}
            slides.append(cur)
        elif b[0] in ("li", "p"):
            if cur is None:
                cur = {"title": title, "bullets": []}
                slides.append(cur)
            t = b[1]
            cur["bullets"].append(t if len(t) < 160 else t[:157] + "…")
        elif b[0] == "table":
            if cur is None:
                cur = {"title": title, "bullets": []}
                slides.append(cur)
            cur["bullets"] += [" — ".join(r) for r in b[1][:6]]
    out = []
    for s in slides:
        bl = s["bullets"]
        for k in range(0, max(1, len(bl)), 6):
            out.append({"title": s["title"] + (" (تابع)" if k else ""), "bullets": bl[k:k + 6]})
    return {"title": title, "slides": out or [{"title": title, "bullets": [text[:200]]}]}


# ------------------------------------------------------------------ Excel
def make_xlsx(title: str, columns: list[str], rows: list[list], sheet: str = "البيانات", accent: str = "1F4E79") -> Path:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\\/*?:\[\]]", " ", sheet)[:31] or "Sheet1"
    ws.sheet_view.rightToLeft = True
    a1 = _hex(accent)
    thin = Side(style="thin", color="C9D3DF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ncol = max(1, len(columns))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    c = ws.cell(row=1, column=1, value=title)
    c.font = Font(name=FONT, size=16, bold=True, color=a1)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30
    for j, col in enumerate(columns, 1):
        h = ws.cell(row=2, column=j, value=col)
        h.font = Font(name=FONT, size=12, bold=True, color="FFFFFF")
        h.fill = PatternFill("solid", fgColor=a1)
        h.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        h.border = border
    ws.row_dimensions[2].height = 24
    zebra = PatternFill("solid", fgColor="F2F6FA")
    for i, row in enumerate(rows, 3):
        for j in range(1, ncol + 1):
            v = row[j - 1] if j - 1 < len(row) else ""
            v = _coerce(v)
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = Font(name=FONT, size=11)
            cell.alignment = Alignment(horizontal="right" if isinstance(v, str) else "center", vertical="center", wrap_text=True)
            cell.border = border
            if i % 2 == 0:
                cell.fill = zebra
    for j, col in enumerate(columns, 1):
        width = max([len(str(col))] + [len(str(r[j - 1])) for r in rows[:500] if j - 1 < len(r)]) + 4
        ws.column_dimensions[get_column_letter(j)].width = max(10, min(60, width))
    ws.freeze_panes = "A3"
    if rows:
        ws.auto_filter.ref = f"A2:{get_column_letter(ncol)}{len(rows) + 2}"
    ws.print_options.horizontalCentered = True
    ws.page_setup.orientation = "landscape" if ncol > 6 else "portrait"
    ws.page_setup.fitToWidth = 1
    out = _out_path(title or "جدول", ".xlsx")
    wb.save(str(out))
    return out


def _coerce(v):
    if isinstance(v, (int, float)) or v is None:
        return v
    s = str(v).strip()
    t = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,"))
    if re.fullmatch(r"-?\d{1,15}", t) and not (len(t) > 1 and t.startswith("0")):
        return int(t)
    if re.fullmatch(r"-?\d{1,3}(,\d{3})*(\.\d+)?|-?\d+\.\d+", t):
        try:
            return float(t.replace(",", ""))
        except ValueError:
            pass
    return s


def table_from_markdown(text: str):
    for b in parse_blocks(text):
        if b[0] == "table" and len(b[1]) >= 1:
            rows = b[1]
            return rows[0], rows[1:]
    lines = [l for l in text.splitlines() if "\t" in l]
    if len(lines) >= 2:
        rows = [l.split("\t") for l in lines]
        return rows[0], rows[1:]
    return None
