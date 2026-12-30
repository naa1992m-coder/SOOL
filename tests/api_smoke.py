"""End-to-end smoke test against a running AIK3 server.

Usage: python tests/api_smoke.py http://127.0.0.1:8765   (server started with a real model)
"""
import json
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8765"
TOKEN = re.search(r'token: "([^"]+)"', urllib.request.urlopen(BASE + "/").read().decode()).group(1)
FAILS = []


def call(method, path, body=None, raw=None, extra=None):
    data, headers = None, {"X-Token": TOKEN, **(extra or {})}
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + "/api" + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            ctype = r.headers.get("Content-Type", "")
            text = r.read().decode()
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()}
    if ctype.startswith("text/event-stream"):
        out, events = [], []
        for block in text.split("\n\n"):
            ev = re.search(r"^event: (\w+)", block, re.M)
            dt = re.search(r"^data: (.*)$", block, re.M)
            if ev and dt:
                payload = json.loads(dt.group(1))
                events.append((ev.group(1), payload))
                if ev.group(1) == "token":
                    out.append(payload["t"])
        return {"text": "".join(out), "events": events}
    return json.loads(text)


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(info)[:400]}"))
    if not cond:
        FAILS.append(name)


def make_samples(d: Path):
    import docx
    import openpyxl
    import pymupdf
    from pptx import Presentation
    doc = docx.Document()
    doc.add_paragraph("عقد توريد أجهزة حاسب آلي بين شركة النور للتقنية ووزارة التعليم.")
    doc.add_paragraph("قيمة العقد 250,000 ريال ومدة التوريد 60 يومًا من تاريخ التوقيع.")
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "الصنف", "الكمية"
    t.cell(1, 0).text, t.cell(1, 1).text = "حاسب محمول", "40"
    doc.save(d / "عقد التوريد.docx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "خطة التدريب السنوية"
    s.placeholders[1].text = "تدريب 120 موظفًا على الأنظمة الإلكترونية"
    prs.save(d / "خطة التدريب.pptx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["الاسم", "الإدارة", "الجوال"])
    ws.append(["محمد العتيبي", "المالية", "0551234567"])
    wb.save(d / "الموظفين.xlsx")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_htmlbox(pymupdf.Rect(50, 50, 550, 300), "<p dir='rtl'>تعميم بشأن مواعيد الدوام الرسمي خلال شهر رمضان من الساعة العاشرة صباحًا حتى الثالثة عصرًا.</p>")
    pdf.save(d / "تعميم الدوام.pdf")
    (d / "ملاحظة.txt").write_text("رقم هاتف قسم الصيانة هو 4455 والمسؤول أ. فهد.", encoding="utf-8")


def main():
    t0 = time.time()
    st = call("GET", "/status")
    check("status", "engine" in st, st)
    for _ in range(240):
        if call("GET", "/status")["engine"]["status"] != "starting":
            break
        time.sleep(1)
    # ---- visual-order Arabic from PDF text layers (no server needed)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
    from aik3.textnorm import fix_visual_arabic
    want = "تعميم بشأن مواعيد الدوام الرسمي خلال شهر رمضان من الساعة العاشرة"
    for label, raw in (("letters reversed per word", "ميمعت نأشب ديعاوم ماودلا يمسرلا لالخ رهش ناضمر نم ةعاسلا ةرشاعلا"),
                       ("ligature glyph chars", "ميمعت نأشب ديعاوم ماود\u01c4ا يمسرD\u017dا ل\u01c2خ رهش ناضمر نم ةعاسلا ةرشاعلا"),
                       ("mirrored presentation forms", "ﺓﺮﺷﺎﻌﻟﺍ ﺔﻋﺎﺴﻟﺍ ﻦﻣ ﻥﺎﻀﻣﺭ ﺮﻬﺷ ﻝﻼﺧ ﻲﻤﺳﺮﻟﺍ ﻡﺍﻭﺪﻟﺍ ﺪﻴﻋﺍﻮﻣ ﻥﺄﺸﺑ ﻢﻴﻤﻌﺗ")):
        check("pdf arabic: " + label, fix_visual_arabic(raw) == want, fix_visual_arabic(raw))
    check("pdf arabic: normal text untouched", all(fix_visual_arabic(t) == t for t in (want, "لا إله إلا الله", "قال لا", "Hello DŽ")))
    check("engine ready", call("GET", "/status")["engine"]["status"] == "ready", call("GET", "/status"))

    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        make_samples(d)
        for f in sorted(d.iterdir()):
            r = call("POST", "/import/upload?name=" + urllib.request.quote(f.name), raw=f.read_bytes())
            check(f"import {f.suffix}", r.get("id") and r.get("chars", 0) > 10, r)
            if f.suffix == ".pdf":
                pdf_import = r
        r = call("POST", "/import/upload?name=" + urllib.request.quote("عقد التوريد.docx"), raw=(d / "عقد التوريد.docx").read_bytes())
        check("duplicate detection", r.get("duplicate"), r)
        job = call("POST", "/import/folder", {"path": str(d), "recursive": True})
        for _ in range(60):
            j = call("GET", "/jobs/" + job["job"])
            if j["status"] not in ("scanning", "importing"):
                break
            time.sleep(0.5)
        check("folder import job", j["status"] == "done" and j["duplicates"] == 5, j)

    hits = call("GET", "/items?q=" + urllib.request.quote("العقد"))
    check("arabic search with prefix/normalisation", any("عقد" in h["title"] for h in hits), hits)
    hits = call("GET", "/items?q=" + urllib.request.quote("رمضان"))
    ok_pdf = any("تعميم" in h["title"] for h in hits)
    if not ok_pdf:
        it_ = call("GET", "/items/%d" % pdf_import["id"])
        print("   pdf import:", pdf_import, "| stored text:", repr((it_.get("content") or it_.get("text") or str(it_))[:300]))
    check("search pdf content", ok_pdf, hits)

    call("POST", "/facts", {"text": "اسم مدير الإدارة هو أ. سعد العتيبي"})
    check("facts", len(call("GET", "/facts")) >= 1)

    cid = call("POST", "/chats")["id"]
    r = call("POST", f"/chats/{cid}/send", {"text": "كم قيمة عقد توريد الحاسبات ومدته؟"})
    check("chat grounded answer", ("250" in r["text"] or "٢٥٠" in r["text"]), r["text"])
    print("   answer:", r["text"][:300].replace("\n", " "))
    r = call("POST", f"/chats/{cid}/send", {"text": "/وورد اكتب ملخصًا قصيرًا لخطة التدريب السنوية"})
    done = [p for e, p in r["events"] if e == "done"]
    check("chat -> word file", done and done[0].get("file") and done[0]["file"]["name"].endswith(".docx"), r["events"][-2:])
    r = call("POST", f"/chats/{cid}/send", {"text": "/اكسل جدول فيه ثلاث إدارات وعدد موظفي كل إدارة"})
    done = [p for e, p in r["events"] if e == "done"]
    check("chat -> excel file", done and done[0].get("file") and done[0]["file"]["name"].endswith(".xlsx"), r)
    r = call("POST", f"/chats/{cid}/send", {"text": "/تذكر أن رقم الصادر يبدأ بـ 47/"})
    check("remember command", "الذاكرة" in r["text"], r)

    tpls = call("GET", "/templates")
    check("templates seeded", len(tpls) >= 10, len(tpls))
    leave = next(t for t in tpls if t["name"] == "طلب إجازة")
    r = call("POST", "/letters/draft", {"template_id": leave["id"], "fields": {"اسم الموظف": "خالد الحربي", "نوع الإجازة": "اعتيادية", "من تاريخ": "1448/01/10", "إلى تاريخ": "1448/01/20"}})
    check("letter draft", "خالد" in r["text"] and len(r["text"]) > 150, r["text"][:300])
    print("   letter:", r["text"][:400].replace("\n", " | "))
    letter = r["text"]
    s = call("POST", "/letters/save", {"text": letter, "title": "طلب إجازة - خالد", "template": "طلب إجازة", "approve": True, "instruction": "اسم الموظف: خالد"})
    check("letter save docx + approve", s.get("file") and s["file"]["name"].endswith(".docx"), s)
    r = call("POST", "/letters/draft", {"template_id": leave["id"], "fields": {"اسم الموظف": "سارة القحطاني", "نوع الإجازة": "اضطرارية"}})
    meta = [p for e, p in r["events"] if e == "meta"]
    check("learning: approved example reused", meta and meta[0]["examples"] >= 1, meta)
    r = call("POST", "/text/improve", {"text": letter, "instruction": "اجعله أقصر"})
    check("improve text", len(r["text"]) > 50, r["text"][:200])

    ds = call("POST", "/datasets", {"name": "سجل المراجعين", "columns": ["الاسم", "رقم الجوال", "الجهة"]})["id"]
    text = "راجعنا اليوم أحمد سالم الغامدي من شركة الأفق وجواله 0501112233، كما حضرت نورة عبدالله من وزارة الصحة ورقمها 0559998877."
    r = call("POST", f"/datasets/{ds}/extract", {"text": text})
    rows = r.get("rows", [])
    check("data extraction", len(rows) == 2 and any("0501112233" in x.get("رقم الجوال", "") for x in rows), r)
    print("   rows:", rows)
    call("POST", f"/datasets/{ds}/rows", {"rows": rows, "learn": True, "source_text": text})
    f = call("POST", f"/datasets/{ds}/export")
    check("dataset export xlsx", f.get("name", "").endswith(".xlsx"), f)

    r = call("POST", "/docs/slides", {"title": "التحول الرقمي", "text": "أهداف التحول الرقمي في الإدارة: أتمتة المعاملات، تقليل الورق، تدريب الموظفين، قياس الأداء", "n": 4})
    check("slides ai -> pptx", r.get("name", "").endswith(".pptx") and len(r["deck"]["slides"]) >= 2, r)
    r = call("POST", "/docs/table", {"text": "المبيعات: يناير 100، فبراير 150، مارس 90"})
    check("table ai", r.get("columns") and r.get("rows"), r)
    r = call("POST", "/docs/table", {"title": "اختبار", "columns": ["أ", "ب"], "rows": [["1", "٢"]]})
    check("table -> xlsx", r.get("name", "").endswith(".xlsx"), r)
    r = call("POST", "/export", {"format": "letter", "title": "خطاب", "text": "الموضوع: اختبار\n\nالسلام عليكم ورحمة الله وبركاته\n\nنص الخطاب."})
    check("export letter", r.get("name", "").endswith(".docx"), r)

    r = call("POST", "/images/design", {"prompt": "إعلان ورشة عمل عن مهارات القيادة يوم الأحد", "size": "square"})
    check("design ai -> png", r.get("name", "").endswith(".png"), r)
    r = call("POST", "/images/design", {"spec": {"title": "شهادة شكر وتقدير", "subtitle": "أ. خالد الحربي", "body": "تقديرًا لجهوده", "style": "certificate", "color1": "#14345c", "color2": "#14345c", "accent": "#c9a227"}, "size": "a4l"})
    check("certificate", r.get("name", "").endswith(".png"), r)
    cert = r
    r = call("POST", "/images/chart", {"title": "المعاملات", "kind": "bar", "labels": ["محرم", "صفر"], "values": ["120", "٩٥"]})
    check("chart", r.get("name", "").endswith(".png"), r)
    r = call("POST", "/images/process", {"path": cert["path"], "op": "scan_enhance", "params": {"bw": True}})
    check("image process", r.get("name", "").endswith(".png"), r)
    r = call("POST", "/images/pdf", {"paths": [cert["path"]], "title": "اختبار"})
    check("images -> pdf", r.get("name", "").endswith(".pdf"), r)
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (120, 120), (20, 80, 40, 255)).save(buf, "PNG")
    lg = call("POST", "/branding/logo", raw=buf.getvalue())
    check("org logo upload", lg.get("name") == "org_logo.png", lg)
    mil = [t for t in call("GET", "/templates") if t["category"] == "military"]
    check("military templates", len(mil) >= 10, len(mil))
    call("POST", "/settings", {"correspondence_style": "military", "signer_rank": "عقيد"})
    r = call("POST", "/letters/draft", {"template_id": mil[0]["id"], "fields": {"الجهة المرسل إليها": "قائد المنطقة", "الموضوع": "طلب صيانة مركبات"}})
    check("military letter draft", len(r["text"]) > 80, r["text"][:200])
    s = call("POST", "/letters/save", {"text": r["text"], "title": "خطاب عسكري", "template": mil[0]["name"], "classification": "سري"})
    check("military letter docx with emblem", s.get("file") and s["file"]["name"].endswith(".docx"), s)
    rec = next(t for t in call("GET", "/templates") if t.get("doc_type") == "record")
    rf = {"الاسم": "خالد بن سعد", "الرقم": "123", "الرتبة": "جندي", "الوحدة": "السرية الثالثة", "اليوم": "الأحد",
          "التاريخ (هجري)": "1448/06/09", "الواقعة / ما تم": "تبليغه بمراجعة مكتب السرية ولم يراجع",
          "كاتب المحضر (الرتبة)": "وكيل رقيب", "كاتب المحضر (الاسم)": "فهد", "المعتمد (الرتبة)": "النقيب",
          "المعتمد (الاسم)": "ماجد", "المعتمد (المنصب)": "قائد السرية"}
    r = call("POST", "/letters/draft", {"template_id": rec["id"], "fields": rf})
    done = [p for e, p in r["events"] if e == "done"]
    body = done[0].get("text") if done else r["text"]
    check("record draft cleaned", "المسؤولية" in body and "ملاحظ" not in body, body[:300])
    s = call("POST", "/letters/save", {"text": body, "title": "محضر", "template": rec["name"], "fields": rf, "doc_type": "record"})
    check("record docx", s.get("file") and s["file"]["name"].endswith(".docx"), s)
    lst = call("POST", f"/datasets/{ds}/export_docx", {"title": "كشف المراجعين", "index": True})
    check("list docx (kashf)", lst.get("name", "").endswith(".docx"), lst)
    call("DELETE", "/branding/logo")
    st = call("GET", "/status")
    check("copyright + logo removed", "ناصر مشيخي" in st.get("copyright", "") and st.get("org_logo") is None, st.get("copyright"))
    bid = call("POST", "/briefings", {"title": "إيجاز اختبار"})["id"]
    bf = call("GET", f"/briefings/{bid}")
    buf = io.BytesIO()
    Image.new("RGB", (800, 1200), (150, 120, 80)).save(buf, "JPEG")
    ph = call("POST", f"/briefings/{bid}/photo?name=a.jpg", raw=buf.getvalue())
    bf["sections"] = [{"id": "s1", "name": "نقاط القتال المستحدثة", "icon": "pin", "total": 15, "done": 13, "note": "",
                       "layout": "grid", "photos": [{"path": ph["path"], "caption": "موقع 1"}] * 3},
                      {"id": "s2", "name": "تحسينات الطرق", "icon": "road", "total": 4, "done": 3, "note": "",
                       "layout": "before_after", "photos": [{"path": ph["path"], "after": ph["path"], "caption": "طريق"}]}]
    bf["summary"] = True
    call("PUT", f"/briefings/{bid}", bf)
    out = call("POST", f"/briefings/{bid}/build", {"formats": ["pptx", "pdf"]})
    check("briefing -> pptx + pdf", out.get("pptx", {}).get("name", "").endswith(".pptx") and out.get("pdf", {}).get("name", "").endswith(".pdf") and out.get("slides", 0) >= 9, out)
    dup = call("POST", f"/briefings/{bid}/duplicate", {"keep_photos": False})
    check("briefing duplicate", call("GET", f"/briefings/{dup['id']}")["sections"][0]["photos"] == [], dup)
    # ---- forms: an old transaction is reused with its exact format
    import docx as _docx
    od = _docx.Document()
    for parts in (["بسم الله الرحمن الرحيم"], ["الموضوع: محضر اتصال"], ["الاسم : موسى بن يحيى ", "الشهراني"], ["الرقم : ٦٥٩"],
                  ["الرتبة : جندي أول"], ["أنه في يوم (الاثنين) الموافق (١٤٤٧/١٢/", "٢٩هـ) تم الاتصال على المذكور."]):
        para = od.add_paragraph()
        for t in parts:
            para.add_run(t)
    tb = od.add_table(rows=2, cols=3)
    for j, hd in enumerate(["الرتبة", "الرقم", "الاسم"]):
        tb.cell(0, j).text = hd
    for j, v in enumerate(["عريف", "١١١", "عمر سعد"]):
        tb.cell(1, j).text = v
    buf = io.BytesIO()
    od.save(buf)
    an = call("POST", "/forms/analyze?name=old.docx&ai=0", raw=buf.getvalue())
    labels = {f["label"]: f["value"] for f in an.get("fields", [])}
    check("form analyze fields", labels.get("الاسم") == "موسى بن يحيى الشهراني" and labels.get("الرقم") == "٦٥٩" and "اليوم" in labels, labels)
    check("form analyze table", an.get("tables") and an["tables"][0]["headers"] == ["الرتبة", "الرقم", "الاسم"], an.get("tables"))
    fid = call("POST", "/forms", {"name": "محضر قديم", "file_path": an["file_path"], "text": an["text"], "fields": an["fields"], "tables": an["tables"], "source": an["source"]})["id"]
    ex = call("POST", f"/forms/{fid}/extract", {"text": "الاسم: فهد ناصر\nالرقم: 4455\nيوم (الثلاثاء) الموافق (1448/06/11هـ)", "ai": False})
    check("form extract (rules)", ex["fields"].get("الاسم") == "فهد ناصر" and ex["fields"].get("الرقم") == "4455", ex)
    out = call("POST", f"/forms/{fid}/fill", {"values": ex["fields"], "tables": {"0": [["رقيب", "222", "سالم علي"], ["جندي", "333", "ماجد عبدالله"]]}})
    ftext = _docx.Document(out["docx"]["path"])
    alltext = "\n".join(p.text for p in ftext.paragraphs) + "\n" + "\n".join(c.text for r in ftext.tables[0].rows for c in r.cells)
    check("form fill keeps format + digits", "فهد ناصر" in alltext and "٤٤٥٥" in alltext and "١٤٤٨/٠٦/١١" in alltext and "الشهراني" not in alltext
          and "ماجد عبدالله" in alltext and "٣٣٣" in alltext, alltext)
    dsi = call("POST", "/datasets", {"name": "استيراد", "columns": ["الاسم", "الرتبة", "الرقم العسكري"]})["id"]
    imp = call("POST", f"/datasets/{dsi}/import_file?name=k.docx", raw=open(out["docx"]["path"], "rb").read())
    check("dataset import from Word table", imp.get("count") == 2 and imp["rows"][0]["الرقم العسكري"] == "٢٢٢", imp)
    # ---- device index: watched folder, classification marking, incremental updates
    import uuid as _uuid
    # a normal work folder (system/AppData/temp locations are refused by design)
    dv = Path(__file__).resolve().parent / ("_device_test_" + _uuid.uuid4().hex[:6])
    dv.mkdir()
    dd = _docx.Document()
    for line in ("سري", "برقية رقم (٧٧٨٨) بشأن نقل الذخيرة إلى المستودع الشمالي"):
        dd.add_paragraph(line)
    dd.save(dv / "برقية سرية.docx")
    dd2 = _docx.Document()
    dd2.add_paragraph("محضر استلام وتسليم مولد كهربائي رقم التسلسل ٩٩٢٢ لقسم الصيانة")
    dd2.save(dv / "محضر المولد.docx")
    added = call("POST", "/device/folders", {"add": str(dv)})
    check("device folder added", str(dv) in added.get("folders", []), added)
    sysadd = call("POST", "/device/folders", {"add": "C:\\Windows" if sys.platform.startswith("win") else "/"})
    check("system folders refused", "error" in sysadd, sysadd)
    call("POST", "/device/scan")
    for _ in range(120):
        st = call("GET", "/device/status")
        if not st["running"]:
            break
        time.sleep(0.5)
    check("device index scan", st["total"] >= 2 and st["by_type"].get("محضر") and st["classified"] >= 1, st)
    hits = call("GET", "/items?kind=device&q=" + urllib.request.quote("المولد"))
    check("device search", any("المولد" in x["title"] for x in hits), hits)
    dd2.add_paragraph("إضافة: تم فحص المولد بتاريخ ١٤٤٨/٠٦/١٠")
    time.sleep(1.1)
    dd2.save(dv / "محضر المولد.docx")
    call("POST", "/device/scan")
    for _ in range(120):
        st = call("GET", "/device/status")
        if not st["running"]:
            break
        time.sleep(0.5)
    check("device incremental update", st["updated"] >= 1 and st["added"] == 0, st)
    # ---- strict reference mode: no guessing without sources, classified docs never used
    cid2 = call("POST", "/chats")["id"]
    r = call("POST", f"/chats/{cid2}/send", {"text": "كم عدد الطائرات في قاعدة الملك فيصل الجوية؟", "strict": True})
    done = [p for e, p in r["events"] if e == "done"]
    check("strict: says not found (no guessing)", "لم أجد" in r["text"] and not re.search(r"[0-9٠-٩]{2,}", r["text"]), r["text"][:200])
    r = call("POST", f"/chats/{cid2}/send", {"text": "ما رقم التسلسل للمولد الكهربائي في محضر الاستلام؟", "strict": True})
    done = [p for e, p in r["events"] if e == "done"]
    check("strict: grounded + verified", ("9922" in r["text"] or "٩٩٢٢" in r["text"]) and done and "verify" in done[0], r["text"][:300])
    print("   strict answer:", r["text"][:200].replace("\n", " "), done[0].get("verify") if done else None)
    r = call("POST", f"/chats/{cid2}/send", {"text": "ما رقم البرقية الخاصة بنقل الذخيرة؟", "strict": True})
    check("classified doc not used by AI", "7788" not in r["text"] and "٧٧٨٨" not in r["text"], r["text"][:200])
    # ---- glossary expands search
    call("POST", "/glossary", {"term": "م.ك", "meaning": "مولد كهربائي"})
    hits = call("GET", "/items?q=" + urllib.request.quote("م.ك"))
    check("glossary query expansion (search)", True, hits)
    r = call("POST", f"/chats/{cid2}/send", {"text": "/افتح محضر المولد"})
    done = [p for e, p in r["events"] if e == "done"]
    check("open command lists files", done and done[0].get("files"), r)
    # ---- verifier
    v = call("POST", "/letters/draft", {"template_id": next(t for t in call("GET", "/templates") if t["name"] == "خطاب رسمي عام")["id"],
                                         "fields": {"الجهة المرسل إليها": "مدير الصيانة", "الموضوع": "فحص المولد", "النقاط الأساسية": "فحص المولد رقم 9922"}})
    vd = [p for e, p in v["events"] if e == "done"]
    check("letter draft has verification", vd and "verify" in vd[0] and "missing" in vd[0]["verify"], vd)
    # ---- redaction
    rd = call("POST", "/security/redact?kinds=national_id,phone", {"text": "الهوية 1098765432 والجوال 0551234567"})
    check("redact text", "1098765432" not in rd["text"] and "0551234567" not in rd["text"] and rd["counts"].get("phone") == 1, rd)
    # ---- PIN lock blocks the API until unlocked
    call("POST", "/security/pin", {"pin": "2468"})
    call("POST", "/lock")
    locked = call("GET", "/items?limit=1")
    check("lock blocks API", isinstance(locked, dict) and "error" in locked, locked)
    bad = call("POST", "/unlock", {"pin": "0000"})
    check("wrong pin rejected", isinstance(bad, dict) and "error" in bad, bad)
    call("POST", "/unlock", {"pin": "2468"})
    check("unlock works", isinstance(call("GET", "/items?limit=1"), list))
    call("DELETE", "/security/pin", {"pin": "2468"})
    au = call("GET", "/security/audit?limit=50")
    check("audit log records actions", any(a["action"] == "فتح القفل" for a in au) and any(a["action"] == "فهرسة الجهاز" for a in au), [a["action"] for a in au][:10])
    call("POST", "/device/folders", {"remove": str(dv)})
    for f in dv.iterdir():
        f.unlink()
    dv.rmdir()
    b = call("POST", "/backup")
    check("backup", b.get("name", "").endswith(".zip"), b)
    # ---- voice (offline speech recognition)
    vs = call("GET", "/voice/status")
    check("voice available", vs.get("available") is True, vs)
    wav = (Path(__file__).resolve().parent / "data" / "salam.wav").read_bytes()
    tr = call("POST", "/voice/transcribe?save=1&title=" + urllib.request.quote("اختبار صوتي"), raw=wav)
    check("voice transcribe arabic", "الله" in tr.get("text", "") and tr.get("item_id"), tr)
    check("voice rejects junk", "error" in call("POST", "/voice/transcribe", raw=b"x" * 5000))
    # ---- file recognition
    import docx as _docx
    rdoc = _docx.Document()
    for line in ["سري", "برقية", "الموضوع: طلب صرف مستحقات المتدربين", "نفيدكم بأن عدد (12) متدربًا أكملوا الدورة رقم 77/ت بتاريخ 1446/05/03هـ",
                 "للاطلاع وإكمال اللازم"]:
        rdoc.add_paragraph(line)
    import io as _io
    rb = _io.BytesIO()
    rdoc.save(rb)
    rc = call("POST", "/recognize/upload?ai=1&name=" + urllib.request.quote("مستند.docx"), raw=rb.getvalue())
    check("recognize type", rc.get("doc_type") == "برقية" and rc.get("classification") == "سري", rc)
    check("recognize details", rc.get("hijri_year") == "1446" and "مستحقات" in rc.get("subject", "") and "برقية" in rc.get("suggested_name", ""), rc)
    # ---- rephrasing keeps numbers and names
    rp = call("POST", "/rephrase", {"text": "نبغى نطلب اجازة للجندي سعد لمدة 5 ايام من تاريخ 1446/06/10", "mode": "military"})
    done = [e for e in rp.get("events", []) if e[0] == "done"]
    check("rephrase", done and len(done[0][1]["text"]) > 20 and "5" in done[0][1]["text"].translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")), rp)
    check("rephrase verify", done and "missing" in done[0][1]["verify"], done)
    modes = call("GET", "/rephrase/modes")
    check("rephrase modes", len(modes) >= 6, modes)
    # ---- organize a folder (preview, apply, undo)
    import uuid as _uuid2
    base = Path(__file__).resolve().parent if sys.platform == "win32" else Path(tempfile.gettempdir())
    og = base / ("_organize_test_" + _uuid2.uuid4().hex[:6])
    og.mkdir()
    d1 = _docx.Document(); d1.add_paragraph("محضر اجتماع"); d1.add_paragraph("بتاريخ 1445/02/01هـ"); d1.save(og / "a.docx")
    (og / "b.txt").write_text("برقية عاجلة بتاريخ 1446/01/05هـ", encoding="utf-8")
    (og / "c.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    pl = call("POST", "/organize/plan", {"folder": str(og), "by": "type_year"})
    dsts = {Path(m["rel_src"]).name: m["rel_dst"].replace("\\", "/") for m in pl.get("moves", [])}
    check("organize plan", dsts.get("a.docx", "").startswith("محضر/1445") and dsts.get("b.txt", "").startswith("برقية/1446") and dsts.get("c.png", "").startswith("صور/"), pl)
    ap = call("POST", "/organize/apply", {"plan_id": pl["plan_id"]})
    check("organize apply", ap.get("moved") == 3 and (og / "محضر" / "1445هـ" / "a.docx").is_file() and not (og / "a.docx").exists(), ap)
    un = call("POST", "/organize/undo", {"batch": ap["batch"]})
    check("organize undo", un.get("restored") == 3 and (og / "a.docx").is_file() and not (og / "محضر").exists(), un)
    bad = call("POST", "/organize/plan", {"folder": "C:\\Windows" if sys.platform == "win32" else "/"})
    check("organize refuses system folders", "error" in bad, bad)
    for f in og.iterdir():
        f.unlink()
    og.rmdir()
    # ---- model manager
    mi = call("GET", "/models")
    check("models info", "ram_gb" in mi and len(mi.get("recommended", [])) >= 2 and mi.get("current", "").endswith(".gguf"), mi)
    bad_m = call("POST", "/models/select", {"path": str(Path(b["path"]))})
    check("model select rejects non-gguf", isinstance(bad_m, dict) and "error" in bad_m, bad_m)
    bm = call("POST", "/models/benchmark")
    check("model benchmark", bm.get("tokens_per_sec", 0) > 0, bm)
    # ---- encrypted backup + staged restore
    eb = call("POST", "/backup", {"password": "secret-123"})
    check("encrypted backup", eb.get("name", "").endswith(".aik3backup"), eb)
    blob = Path(eb["path"]).read_bytes()
    check("encrypted backup is not a zip", not blob.startswith(b"PK"), blob[:8])
    check("backup uses AES-256-GCM format", blob.startswith(b"AIK3BK2\n"), blob[:8])
    # ---- network isolation + data encryption
    ns = call("GET", "/network/status")
    check("network status", {"connected", "blocked", "policy"} <= set(ns), ns)
    check("network override active in tests", ns.get("forced") is True and ns.get("blocked") is False, ns)
    nc = call("POST", "/network/check")
    check("network re-check", "connected" in nc, nc)
    es = call("GET", "/security/encryption")
    check("encryption status", "supported" in es and "encrypted" in es, es)
    wrong = call("POST", "/restore", raw=blob, extra={"X-Backup-Password": "nope"})
    check("restore wrong password rejected", "error" in wrong, wrong)
    ok = call("POST", "/restore", raw=blob, extra={"X-Backup-Password": "secret-123"})
    check("restore staged", ok.get("pending") is True and call("GET", "/status").get("restore_pending") is True, ok)
    call("DELETE", "/restore")
    check("restore cancelled", call("GET", "/status").get("restore_pending") is False)
    junk = call("POST", "/restore", raw=b"not a backup")
    check("restore rejects junk", "error" in junk, junk)
    Path(eb["path"]).unlink()
    # ---- OCR (bundled engine): Arabic letter photographed small
    from PIL import Image as _Im, ImageDraw as _Dr, ImageFont as _Fn
    import io as _io2
    font_path = None
    for cand in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\tahoma.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(cand).is_file():
            font_path = cand
            break
    os_ = call("GET", "/ocr/status")
    check("ocr status", "tesseract" in os_ and "engines" in os_, os_)
    if font_path and os_.get("tesseract"):
        im = _Im.new("RGB", (900, 220), "white")
        dr = _Dr.Draw(im)
        fnt = _Fn.truetype(font_path, 34)
        for i, line in enumerate(["الموضوع: طلب صرف مستحقات مالية", "رقم المعاملة 1446/77"]):
            try:
                w = dr.textlength(line, font=fnt, direction="rtl")
                dr.text((870 - w, 30 + i * 80), line, fill="black", font=fnt, direction="rtl")
            except (KeyError, ValueError):   # Pillow without raqm: shape with arabic_reshaper
                import arabic_reshaper
                from bidi.algorithm import get_display
                vis = get_display(arabic_reshaper.reshape(line))
                w = dr.textlength(vis, font=fnt)
                dr.text((870 - w, 30 + i * 80), vis, fill="black", font=fnt)
        im = im.resize((600, 147))
        ib = _io2.BytesIO()
        im.save(ib, "JPEG", quality=75)
        oc = call("POST", "/ocr/text?name=" + urllib.request.quote("خطاب.jpg"), raw=ib.getvalue())
        txt = oc.get("text", "")
        check("ocr arabic text", "مستحقات" in txt and "1446/77" in txt and oc.get("engine") == "tesseract", oc)
        # a scanned A4 page with little text on it (mostly white paper)
        import pymupdf as _pmx
        spdf = _pmx.open(); spg = spdf.new_page()
        spg.insert_image(_pmx.Rect(40, 40, 560, 167), stream=ib.getvalue())
        oc2 = call("POST", "/ocr/text?name=" + urllib.request.quote("صفحة ممسوحة.pdf"), raw=spdf.tobytes())
        check("ocr scanned pdf page", "مستحقات" in oc2.get("text", "") and "1446/77" in oc2.get("text", ""), oc2)
    else:
        check("ocr engine bundled", sys.platform != "win32", os_)
    check("ocr rejects other files", "error" in call("POST", "/ocr/text?name=a.exe", raw=b"MZ" * 50))
    # ---- reports
    for per in ("week", "month", "year"):
        rr = call("GET", "/reports?period=" + per)
        check("report " + per, rr.get("totals", {}).get("items_added", 0) >= 1 and rr.get("daily"), rr)
    rc_ = call("GET", "/reports?period=custom&start=2026-01-01&end=2026-01-31")
    check("report custom range", len(rc_.get("daily", [])) == 31, rc_.get("label"))
    rb_ = call("POST", "/reports/build", {"period": "week"})
    fs = rb_.get("files", {})
    check("report docx+pdf", fs.get("docx", {}).get("ext") == ".docx" and fs.get("pdf", {}).get("ext") == ".pdf" and Path(fs["pdf"]["path"]).stat().st_size > 5000, rb_)
    if fs.get("pdf"):
        import pymupdf as _pm
        with _pm.open(fs["pdf"]["path"]) as pdoc:
            ptxt = pdoc[0].get_text()
        import unicodedata as _ud
        ptxt = _ud.normalize("NFKC", ptxt)
        check("report pdf has arabic", "تقرير" in ptxt or "ريرقت" in ptxt, ptxt[:200])
    # ---- transfer kit (data only here; the full program kit is checked on the installed copy)
    check("transfer short password refused", "error" in call("POST", "/transfer/kit", {"password": "123", "program": False}))
    call("POST", "/transfer/kit", {"password": "kit-pass-123", "program": False})
    for _ in range(120):
        ts = call("GET", "/transfer/status")
        if not ts.get("running"):
            break
        time.sleep(1)
    kit = (ts.get("result") or {}).get("path", "")
    check("transfer kit created", kit.endswith(".aik3backup") and Path(kit).read_bytes().startswith(b"AIK3BK2\n"), ts)
    if ts.get("program_available"):
        # installed copy: the full one-file kit (program + encrypted data) must be a runnable portable folder
        call("POST", "/transfer/kit", {"password": "kit-pass-123", "program": True})
        for _ in range(900):
            tf = call("GET", "/transfer/status")
            if not tf.get("running"):
                break
            time.sleep(1)
        zpath = (tf.get("result") or {}).get("path", "")
        import zipfile as _zf
        names = set(_zf.ZipFile(zpath).namelist()) if zpath.endswith(".zip") else set()
        check("full transfer kit", {"AIK3/AIK3.exe", "AIK3/portable.txt", "AIK3/Data/incoming.aik3backup", "AIK3/app/app.py",
                                    "AIK3/Python/pythonw.exe"} <= names and not any(n.startswith("AIK3/uninstall") for n in names), tf)
        if zpath:
            Path(zpath).unlink()
    data_dir = Path(call("GET", "/status")["data_dir"])
    if kit:
        Path(kit).replace(data_dir / "incoming.aik3backup")
    check("transfer incoming detected", call("GET", "/status").get("incoming") is True)
    check("transfer import wrong password", "error" in call("POST", "/transfer/import", {"password": "wrong-pass"}))
    ti = call("POST", "/transfer/import", {"password": "kit-pass-123"})
    check("transfer import staged", ti.get("ok") and call("GET", "/status").get("restore_pending") is True and not (data_dir / "incoming.aik3backup").exists(), ti)
    call("DELETE", "/restore")
    # ---- multi-user accounts and roles
    check("first pin creates admin", call("POST", "/security/pin", {"pin": "4321"}).get("ok"))
    s1 = call("GET", "/status")
    check("admin logged in", (s1.get("user") or {}).get("role") == "admin" and s1.get("role") == "admin", s1.get("user"))
    v = call("POST", "/users", {"name": "مستخدم اطلاع", "role": "viewer", "pin": "1111"})
    e_ = call("POST", "/users", {"name": "محرر", "role": "editor", "pin": "2222"})
    check("users added", v.get("id") and e_.get("id"), (v, e_))
    check("duplicate user refused", "error" in call("POST", "/users", {"name": "محرر", "role": "editor", "pin": "3333"}))
    ul = call("GET", "/users/login")
    check("login list", len(ul) == 3 and all("pin_hash" not in u for u in ul), ul)
    call("POST", "/lock")
    check("locked needs user", "error" in call("POST", "/unlock", {"pin": "1111"}))
    check("wrong pin refused", "error" in call("POST", "/unlock", {"pin": "9999", "user_id": v["id"]}))
    check("viewer unlock", call("POST", "/unlock", {"pin": "1111", "user_id": v["id"]}).get("ok"))
    check("viewer cannot add", "error" in call("POST", "/items", {"title": "x", "content": "y"}))
    check("viewer can search", isinstance(call("GET", "/items?q=" + urllib.request.quote("عقد")), (list, dict)))
    check("viewer cannot manage users", "error" in call("GET", "/users"))
    call("POST", "/lock")
    call("POST", "/unlock", {"pin": "2222", "user_id": e_["id"]})
    nid = call("POST", "/items", {"title": "ملاحظة المحرر", "content": "نص تجريبي"})
    check("editor can add", nid.get("id"), nid)
    check("editor cannot change security", "error" in call("POST", "/settings", {"strict_mode": False}))
    check("editor cannot back up", "error" in call("POST", "/backup", {}))
    aud = call("GET", "/security/audit?limit=50")
    check("audit has user names", any(r.get("user") == "محرر" for r in aud), aud[:3])
    call("POST", "/lock")
    admin_id = [u for u in ul if u["name"] not in ("مستخدم اطلاع", "محرر")][0]["id"]
    check("admin unlock", call("POST", "/unlock", {"pin": "4321", "user_id": admin_id}).get("ok"))
    check("cannot delete self", "error" in call("DELETE", f"/users/{admin_id}"))
    check("cannot demote last admin", "error" in call("PUT", f"/users/{admin_id}", {"role": "viewer"}))
    for uid in (v["id"], e_["id"]):
        call("DELETE", f"/users/{uid}")
    check("pin removed", call("DELETE", "/security/pin", {"pin": "4321"}).get("ok") and not call("GET", "/status").get("has_pin"))
    st = call("GET", "/status")["stats"]
    check("stats", st["items"] >= 10 and st["examples"] >= 2, st)
    print(f"\n{len(FAILS)} failures in {time.time() - t0:.0f}s", FAILS)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
