"""Work reports and statistics for a period (week, month, custom): numbers, charts, Word and PDF.

Everything is computed from the local database (library, outputs, forms, briefings, chats,
organising log and the audit trail), so a report only ever states what actually happened.
"""
import datetime as dt
import html
import os
import time
from collections import Counter
from pathlib import Path

from . import config, db

KIND_LABELS = {"document": "مستندات", "scan": "ممسوحات", "image": "صور", "letter": "خطابات", "note": "ملاحظات",
               "output": "ملفات مُنشأة", "chat": "محادثات محفوظة", "device": "من الجهاز", "audio": "تفريغات صوتية"}
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def period_range(period: str = "week", start: str = "", end: str = "") -> tuple[float, float, str]:
    """-> (since, until, label). Dates are local; custom range uses YYYY-MM-DD (end inclusive)."""
    today = dt.date.today()
    if period == "custom" and start:
        a = dt.date.fromisoformat(start)
        b = dt.date.fromisoformat(end) if end else today
        if b < a:
            a, b = b, a
        label = f"من {a.isoformat()} إلى {b.isoformat()}"
        b = b + dt.timedelta(days=1)
    elif period == "month":
        a = today.replace(day=1)
        b = (a + dt.timedelta(days=32)).replace(day=1)
        label = f"شهر {AR_MONTHS[a.month - 1]} {a.year}"
    elif period == "last_month":
        b = today.replace(day=1)
        a = (b - dt.timedelta(days=1)).replace(day=1)
        label = f"شهر {AR_MONTHS[a.month - 1]} {a.year}"
    elif period == "year":
        a, b = dt.date(today.year, 1, 1), dt.date(today.year + 1, 1, 1)
        label = f"عام {today.year}"
    else:   # the last 7 days including today
        a, b = today - dt.timedelta(days=6), today + dt.timedelta(days=1)
        label = f"الأسبوع من {a.isoformat()} إلى {today.isoformat()}"
    ts = lambda d: time.mktime(d.timetuple())
    return ts(a), ts(b), label


def _count(sql: str, args=()) -> int:
    try:
        return int(db.conn().execute(sql, args).fetchone()[0] or 0)
    except Exception:
        return 0


def _totals(since: float, until: float) -> dict:
    r = (since, until)
    a = lambda action: _count("SELECT COUNT(*) FROM audit WHERE ts>=? AND ts<? AND action=?", r + (action,))
    return {
        "items_added": _count("SELECT COUNT(*) FROM items WHERE created>=? AND created<?", r),
        "letters": _count("SELECT COUNT(*) FROM items WHERE kind='letter' AND created>=? AND created<?", r),
        "outputs": _count("SELECT COUNT(*) FROM items WHERE kind='output' AND created>=? AND created<?", r),
        "forms_filled": _count("SELECT COUNT(*) FROM form_fills WHERE created>=? AND created<?", r),
        "briefings": _count("SELECT COUNT(*) FROM briefings WHERE updated>=? AND updated<?", r),
        "questions": _count("SELECT COUNT(*) FROM messages WHERE role='user' AND created>=? AND created<?", r),
        "files_organized": _count("SELECT COUNT(*) FROM organize_log WHERE undone=0 AND ts>=? AND ts<?", r),
        "ocr": a("استخراج نص من صورة"),
        "transcripts": a("تفريغ تسجيل صوتي"),
        "logins": a("فتح القفل"),
        "operations": _count("SELECT COUNT(*) FROM audit WHERE ts>=? AND ts<?", r),
    }


TOTAL_LABELS = {
    "items_added": "إضافات إلى المكتبة", "letters": "خطابات محفوظة", "outputs": "ملفات مُنشأة (وورد/باوربوينت/إكسل)",
    "forms_filled": "معاملات من النماذج", "briefings": "إيجازات أُنشئت أو عُدّلت", "questions": "أسئلة للمساعد الذكي",
    "files_organized": "ملفات رُتّبت", "ocr": "صور استُخرج نصها", "transcripts": "تسجيلات صوتية فُرّغت",
    "logins": "مرات تسجيل الدخول", "operations": "إجمالي العمليات المسجلة",
}


def compute(period: str = "week", start: str = "", end: str = "") -> dict:
    since, until, label = period_range(period, start, end)
    c = db.conn()
    totals = _totals(since, until)
    span = until - since
    prev = _totals(since - span, since)
    kinds = Counter({r[0]: r[1] for r in c.execute(
        "SELECT kind, COUNT(*) FROM items WHERE created>=? AND created<? GROUP BY kind", (since, until))})
    days = int(round(span / 86400))
    daily = []
    group_by_month = days > 62
    buckets: dict[str, int] = {}
    for (ts,) in c.execute("SELECT ts FROM audit WHERE ts>=? AND ts<?", (since, until)):
        d = dt.date.fromtimestamp(ts)
        buckets[d.strftime("%Y-%m") if group_by_month else d.isoformat()] = buckets.get(
            d.strftime("%Y-%m") if group_by_month else d.isoformat(), 0) + 1
    for (ts,) in c.execute("SELECT created FROM items WHERE created>=? AND created<?", (since, until)):
        d = dt.date.fromtimestamp(ts)
        k = d.strftime("%Y-%m") if group_by_month else d.isoformat()
        buckets[k] = buckets.get(k, 0) + 1
    d0 = dt.date.fromtimestamp(since)
    if group_by_month:
        seen = []
        for i in range(days):
            k = (d0 + dt.timedelta(days=i)).strftime("%Y-%m")
            if k not in seen:
                seen.append(k)
        daily = [{"day": k, "label": AR_MONTHS[int(k[5:]) - 1], "count": buckets.get(k, 0)} for k in seen]
    else:
        for i in range(days):
            d = d0 + dt.timedelta(days=i)
            daily.append({"day": d.isoformat(), "label": d.strftime("%m/%d"), "count": buckets.get(d.isoformat(), 0)})
    top_actions = [{"action": r[0], "count": r[1]} for r in c.execute(
        "SELECT action, COUNT(*) n FROM audit WHERE ts>=? AND ts<? GROUP BY action ORDER BY n DESC LIMIT 10", (since, until))]
    by_user = [{"user": r[0] or "بدون حساب", "count": r[1]} for r in c.execute(
        "SELECT user, COUNT(*) n FROM audit WHERE ts>=? AND ts<? GROUP BY user ORDER BY n DESC LIMIT 20", (since, until))]
    recent = [{"title": r[0], "kind": KIND_LABELS.get(r[1], r[1]), "created": r[2]} for r in c.execute(
        "SELECT title, kind, created FROM items WHERE created>=? AND created<? ORDER BY created DESC LIMIT 15", (since, until))]
    library = {"total": _count("SELECT COUNT(*) FROM items"),
               "kinds": {KIND_LABELS.get(k, k): n for k, n in c.execute("SELECT kind, COUNT(*) FROM items GROUP BY kind")}}
    return {"label": label, "since": since, "until": until, "period": period, "totals": totals, "previous": prev,
            "labels": TOTAL_LABELS, "kinds": {KIND_LABELS.get(k, k): n for k, n in kinds.most_common()},
            "daily": daily, "by_month": group_by_month, "top_actions": top_actions, "by_user": by_user,
            "recent": recent, "library": library, "generated": time.time()}


# ------------------------------------------------------------------ export
def _summary_lines(r: dict) -> list[str]:
    t, p = r["totals"], r["previous"]
    out = []
    for k, lbl in TOTAL_LABELS.items():
        if t[k] or p[k]:
            diff = t[k] - p[k]
            trend = "" if not p[k] and not diff else (f" (بزيادة {diff} عن الفترة السابقة)" if diff > 0 else
                                                      f" (بنقص {-diff} عن الفترة السابقة)" if diff < 0 else " (مثل الفترة السابقة)")
            out.append(f"{lbl}: {t[k]}{trend}")
    return out or ["لا توجد عمليات مسجلة في هذه الفترة."]


def _charts(r: dict) -> list[Path]:
    from . import imaging
    charts = []
    if any(d["count"] for d in r["daily"]):
        charts.append(imaging.make_chart("bar", "النشاط " + ("الشهري" if r["by_month"] else "اليومي"),
                                         [d["label"] for d in r["daily"]], [d["count"] for d in r["daily"]]))
    if r["kinds"]:
        charts.append(imaging.make_chart("pie", "ما أُضيف إلى المكتبة حسب النوع", list(r["kinds"]), list(r["kinds"].values())))
    return charts


def _title(r: dict) -> str:
    org = (db.get_setting("org_name", "") or "").strip()
    return "تقرير إنجاز العمل — " + r["label"] + (f" — {org}" if org else "")


def to_docx(r: dict, charts=None) -> Path:
    from docx.shared import Cm
    from . import office
    office._use_settings_digits()
    d = office._new_document(2.0)
    office._add_par(d, _title(r), size=20, bold=True, align="center", color="1F4E79", space_after=4)
    office._add_par(d, "أُعدّ في " + time.strftime("%Y-%m-%d %H:%M") + " — من سجلات التطبيق على هذا الجهاز", size=11,
                    align="center", color="666666", space_after=12)
    office._add_par(d, "ملخص الأرقام", size=15, bold=True, color="1F4E79")
    t, p = r["totals"], r["previous"]
    rows = [(lbl, t[k], p[k]) for k, lbl in TOTAL_LABELS.items() if t[k] or p[k]]
    tb = d.add_table(rows=1, cols=3)
    tb.style = "Table Grid"
    office._rtl_table(tb)
    for cell, txt in zip(tb.rows[0].cells, ("البند", "هذه الفترة", "الفترة السابقة")):
        office._cell_lines(cell, [txt], size=12, bold=True, color="FFFFFF")
        office._shade(cell, "1F4E79")
    for lbl, a, b in rows or [("لا توجد عمليات مسجلة", 0, 0)]:
        cells = tb.add_row().cells
        office._cell_lines(cells[0], [lbl], align="right", size=12, bold=False)
        office._cell_lines(cells[1], [office.digits(str(a))], size=12, bold=True)
        office._cell_lines(cells[2], [office.digits(str(b))], size=12, bold=False)
    for chart in (charts if charts is not None else _charts(r)):
        par = d.add_paragraph()
        office._rtl_paragraph(par, "center")
        par.add_run().add_picture(str(chart), width=Cm(15))
    if r["by_user"] and any(u["user"] != "بدون حساب" for u in r["by_user"]):
        office._add_par(d, "النشاط حسب المستخدم", size=15, bold=True, color="1F4E79")
        for u in r["by_user"]:
            office._add_par(d, f"• {u['user']}: {office.digits(str(u['count']))} عملية", size=12)
    if r["top_actions"]:
        office._add_par(d, "أكثر العمليات تكرارًا", size=15, bold=True, color="1F4E79")
        for a in r["top_actions"]:
            office._add_par(d, f"• {a['action']}: {office.digits(str(a['count']))}", size=12)
    if r["recent"]:
        office._add_par(d, "آخر ما أُضيف إلى المكتبة", size=15, bold=True, color="1F4E79")
        for it in r["recent"]:
            office._add_par(d, f"• {it['title']} ({it['kind']}) — {time.strftime('%Y-%m-%d', time.localtime(it['created']))}", size=12)
    office._add_par(d, "الخلاصة", size=15, bold=True, color="1F4E79")
    for ln in _summary_lines(r):
        office._add_par(d, "• " + office.digits(ln), size=12)
    out = office._out_path(_title(r), ".docx")
    d.save(str(out))
    return out


def to_pdf(r: dict, charts=None) -> Path:
    import pymupdf
    from . import imaging, office
    reg = imaging._font_file("regular")
    bold = imaging._font_file("bold")
    charts = charts if charts is not None else _charts(r)
    arch = pymupdf.Archive()
    css = "*{font-family:AR;} body{direction:rtl;font-size:11pt;color:#222} h1{font-size:18pt;color:#1F4E79;text-align:center;margin:0} " \
          ".sub{color:#666;text-align:center;font-size:9pt;margin-bottom:10pt} h2{font-size:13pt;color:#1F4E79;margin:12pt 0 4pt} " \
          "table{border-collapse:collapse;width:100%} td,th{border:1px solid #9aa9b8;padding:3pt 5pt} th{background:#1F4E79;color:#fff} " \
          "td.n{text-align:center;font-weight:bold} img{width:420pt} p.c{text-align:center}"
    if reg:
        arch.add(os.path.dirname(reg))
        css = "@font-face{font-family:AR;src:url(%s);}" % os.path.basename(reg) + (
            "@font-face{font-family:AR;src:url(%s);font-weight:bold;}" % os.path.basename(bold)
            if bold and os.path.dirname(bold) == os.path.dirname(reg) else "") + css
    for ch in charts:
        arch.add(str(ch.parent))
    e = lambda s: html.escape(office.digits(str(s)))
    t, p = r["totals"], r["previous"]
    rows = "".join(f"<tr><td>{e(l)}</td><td class='n'>{e(t[k])}</td><td class='n'>{e(p[k])}</td></tr>"
                   for k, l in TOTAL_LABELS.items() if t[k] or p[k]) or "<tr><td colspan='3'>لا توجد عمليات مسجلة</td></tr>"
    body = [f"<h1>{e(_title(r))}</h1><p class='sub'>أُعدّ في {e(time.strftime('%Y-%m-%d %H:%M'))} — من سجلات التطبيق على هذا الجهاز</p>",
            f"<h2>ملخص الأرقام</h2><table><tr><th>البند</th><th>هذه الفترة</th><th>الفترة السابقة</th></tr>{rows}</table>"]
    for ch in charts:
        body.append(f"<p class='c'><img src='{html.escape(ch.name)}'/></p>")
    if r["by_user"] and any(u["user"] != "بدون حساب" for u in r["by_user"]):
        body.append("<h2>النشاط حسب المستخدم</h2><ul>" + "".join(f"<li>{e(u['user'])}: {e(u['count'])} عملية</li>" for u in r["by_user"]) + "</ul>")
    if r["top_actions"]:
        body.append("<h2>أكثر العمليات تكرارًا</h2><ul>" + "".join(f"<li>{e(a['action'])}: {e(a['count'])}</li>" for a in r["top_actions"]) + "</ul>")
    body.append("<h2>الخلاصة</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in _summary_lines(r)) + "</ul>")
    story = pymupdf.Story(html="<body dir='rtl'>" + "".join(body) + "</body>", user_css=css, archive=arch)
    out = office._out_path(_title(r), ".pdf")
    writer = pymupdf.DocumentWriter(str(out))
    page = pymupdf.paper_rect("a4")
    where = page + (40, 40, -40, -50)
    more = True
    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return out


def build(period: str = "week", start: str = "", end: str = "", formats=("docx", "pdf")) -> dict:
    config.ensure_dirs()
    r = compute(period, start, end)
    charts = _charts(r)
    files = {}
    try:
        if "docx" in formats:
            files["docx"] = to_docx(r, charts)
        if "pdf" in formats:
            files["pdf"] = to_pdf(r, charts)
    finally:
        for c in charts:                    # charts live inside the documents; drop the loose PNGs
            Path(c).unlink(missing_ok=True)
    return {"report": r, "files": files}
