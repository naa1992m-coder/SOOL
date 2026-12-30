"""Prompt building: memory, library grounding, learned examples and structured outputs."""
import datetime
import re

from . import db, llm

BASE_SYSTEM = (
    "أنت «ك3»، مساعد عمل ذكي يعمل محليًا على جهاز المستخدم دون إنترنت. "
    "تتقن العربية الفصحى وصياغة الخطابات والمعاملات الرسمية وإدخال البيانات وتنظيمها وتنفيذ الأوامر بدقة. "
    "أجب بإيجاز ووضوح وبالعربية ما لم يُطلب غير ذلك. "
    "إذا أُعطيت مقتطفات من مكتبة المستخدم فاعتمد عليها واذكر عنوان المصدر، ولا تختلق معلومات غير موجودة. "
    "إذا نقصت معلومة ضرورية فاتركها بين قوسين مربعين مثل [التاريخ] بدل اختراعها."
)


def org_block() -> str:
    s = db.all_settings()
    parts = []
    military = s.get("correspondence_style") == "military"
    fields = [("org_name", "الجهة"), ("org_unit", "الوحدة" if military else "الإدارة")]
    if military:
        fields += [("signer_rank", "رتبة الموقّع")]
    fields += [("signer_name", "اسم الموقّع"), ("signer_title", "منصب الموقّع")]
    if military:
        fields += [("military_no", "الرقم العسكري للموقّع")]
    fields += [("city", "المدينة")]
    for key, label in fields:
        if s.get(key):
            parts.append(f"{label}: {s[key]}")
    if military:
        parts.append("نمط المراسلات: عسكري (التزم بصيغ المخاطبة العسكرية والرتب والانضباط في العبارة).")
    return "\n".join(parts)


def system_prompt(extra: str = "") -> str:
    parts = [BASE_SYSTEM, "تاريخ اليوم: " + datetime.date.today().strftime("%Y-%m-%d")]
    org = org_block()
    if org:
        parts.append("بيانات جهة العمل:\n" + org)
    facts = db.list_facts()
    if facts:
        parts.append("معلومات دائمة يجب مراعاتها (ذاكرة المستخدم):\n" + "\n".join("- " + f["text"] for f in facts[-40:]))
    gl = db.list_glossary()
    if gl:
        parts.append("مسرد المصطلحات والاختصارات المعتمدة لدى المستخدم:\n" + "\n".join(f"- {g['term']} = {g['meaning']}" for g in gl[:80]))
    if extra:
        parts.append(extra)
    return "\n\n".join(parts)


def _context_block(sources: list[dict]) -> str:
    if not sources:
        return ""
    lines = ["مقتطفات من مكتبة المستخدم (استخدمها عند الحاجة):"]
    for i, s in enumerate(sources, 1):
        lines.append(f"[{i}] «{s['title']}»:\n{s['text']}")
    return "\n\n".join(lines)


# ------------------------------------------------------------------ commands / intents
COMMANDS = {
    "word": ("/وورد", "/word"),
    "pptx": ("/عرض", "/باوربوينت", "/pptx"),
    "xlsx": ("/اكسل", "/إكسل", "/excel"),
    "remember": ("/تذكر", "/احفظ_معلومة"),
    "search": ("/بحث", "/search"),
    "save": ("/احفظ", "/save"),
    "image": ("/صورة", "/تصميم"),
    "open": ("/افتح", "/ملف", "/open"),
}

_OPEN_RE = re.compile(r"^\s*(افتح|افتحي|اعرض|أعرض|وين|أين|اين|ابحث عن|ابغى|أبغى|ابي|أبي|أريد|اريد)\s+(لي\s+)?(ملف|مستند|خطاب|محضر|كشف|برقية|تعميم|تقرير|معاملة|الملف)\b")


_WRITE_RE = re.compile(r"^\s*(اكتب|أكتب|صغ|صِغ|صياغة|حرر|حرّر|جهز|جهّز|سو|سوي|أنشئ|انشئ|اعمل|ترجم|لخص|لخّص|حسّن|حسن|عدل|عدّل|اقترح|ولّد|ولد)\b")
_QUESTION_RE = re.compile(r"[؟?]|^\s*(كم|ما|ماذا|متى|أين|اين|وين|من|مين|هل|كيف|لماذا|ليش|وش|ايش|إيش|اذكر|أذكر|أعطني|اعطني|عطني|ابحث|ما هو|ما هي)\b")


def looks_like_question(text: str) -> bool:
    """A request for information (answer must come from files) rather than a writing task."""
    if _WRITE_RE.search(text):
        return False
    return bool(_QUESTION_RE.search(text))


def detect_open(text: str) -> bool:
    return bool(_OPEN_RE.search(text))


STRICT_RULES = (
    "وضع المرجع الصارم مفعّل: أجب فقط مما ورد في مقتطفات المكتبة أعلاه. "
    "اذكر رقم المصدر بين قوسين مربعين بعد كل معلومة مثل [1]. انقل الأرقام والتواريخ والأسماء حرفيًا كما وردت. "
    "لا تضف أي رقم أو تاريخ أو اسم أو جهة غير موجودة في المقتطفات، ولا تستنتج ما ليس مكتوبًا. "
    "إذا لم تجد الجواب في المقتطفات فقل بوضوح: «لم أجد ذلك في الملفات المفهرسة» ثم اذكر ما وجدته مما قد يفيد."
)

_INTENT_PATTERNS = [
    ("pptx", re.compile(r"(باور\s?بوينت|بوربوينت|عرض\s+تقديمي|شرائح|pptx|powerpoint)", re.I)),
    ("xlsx", re.compile(r"(إكسل|اكسل|اكسيل|excel|xlsx|جدول\s+بيانات)", re.I)),
    ("word", re.compile(r"(وورد|ورد\b|word|docx|ملف\s+نصي)", re.I)),
    ("image", re.compile(r"(صمم|صمّم|تصميم|بطاقة|بوستر|ملصق|شهادة\s+تقدير|صورة)", re.I)),
]


def parse_command(text: str) -> tuple[str | None, str]:
    t = text.strip()
    for cmd, aliases in COMMANDS.items():
        for a in aliases:
            if t == a or t.startswith(a + " "):
                return cmd, t[len(a):].strip()
    return None, text


def detect_intent(text: str) -> str | None:
    if not re.search(r"(اعمل|سوّ|سو|أنشئ|انشئ|اصنع|جهز|جهّز|حول|حوّل|صدّر|صدر|اكتب|اعد|أعد|ابغى|أبغى|ابي|أريد|اريد|make|create)", text, re.I):
        return None
    for name, pat in _INTENT_PATTERNS:
        if pat.search(text):
            return name
    return None


# ------------------------------------------------------------------ chat
def build_chat(chat_id: int, user_text: str, use_library: bool = True, item_ids: list[int] | None = None,
               intent: str | None = None, strict: bool = False):
    """The system message is identical on every turn (so the engine reuses its cached reading of it);
    everything that depends on the question goes into the last user message."""
    sources = db.retrieve_context(user_text, item_ids=item_ids) if (use_library or item_ids) else []
    extra = ""
    if intent == "word":
        extra += "\nالمستخدم يريد مستندًا: اكتب المحتوى كاملًا ومنظمًا بعناوين (#) وبنود (-) جاهزًا للحفظ في ملف وورد، دون مقدمات."
    elif intent == "pptx":
        extra += "\nالمستخدم يريد عرضًا تقديميًا: اكتب محتوى الشرائح بعناوين واضحة (#) وتحت كل عنوان 3 إلى 5 نقاط قصيرة (-)."
    elif intent == "xlsx":
        extra += "\nالمستخدم يريد جدول إكسل: قدّم البيانات في جدول Markdown واضح بأعمدة مسماة."
    examples = db.best_examples("chat", user_text, k=1)
    if examples:
        extra += "\n\nمثال معتمد سابقًا من المستخدم على الأسلوب المفضل:\nالطلب: %s\nالرد: %s" % (
            examples[0]["instruction"][:600], examples[0]["output"][:1500])
    msgs = [{"role": "system", "content": system_prompt()}]
    history = db.chat_messages(chat_id)[-10:]
    if history and history[-1]["role"] == "user":
        history = history[:-1]          # the current question (just stored) is added below with its context
    for m in history:
        if m["role"] in ("user", "assistant"):
            msgs.append({"role": m["role"], "content": m["content"][:4000]})
    parts = []
    ctx = _context_block(sources)
    if ctx:
        parts.append(ctx)
        if strict:
            parts.append(STRICT_RULES)
    if extra.strip():
        parts.append("تعليمات لهذا الطلب:" + extra)
    content = ("\n\n".join(parts) + "\n\n---\nسؤال/طلب المستخدم:\n" + user_text) if parts else user_text
    msgs.append({"role": "user", "content": content})
    return msgs, sources


def chat_title(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return (t[:48] + "…") if len(t) > 50 else (t or "محادثة جديدة")


# ------------------------------------------------------------------ letters & transactions
def letter_messages(template: dict, fields: dict, notes: str = "", tone: str = "رسمي", length: str = "متوسط"):
    cat = template.get("category") or "letter"
    query = template["name"] + " " + " ".join(str(v) for v in fields.values()) + " " + notes
    examples = db.best_examples("letter:" + template["name"], query, k=2) or db.best_examples(cat, query, k=2)
    guide = template.get("body") or ""
    sys = system_prompt("مهمتك الآن: صياغة «%s». %s\nالنبرة: %s. الطول: %s.\n"
                        "مهم: اذكر في النص كل البيانات المعطاة كما هي (الأسماء والرتب والأرقام والتواريخ) دون حذف أو تغيير، "
                        "ولا تخلط بين صاحب الطلب والجهة المرسل إليها." % (template["name"], guide, tone, length))
    msgs = [{"role": "system", "content": sys}]
    for ex in examples:
        msgs.append({"role": "user", "content": "اكتب «%s» بالبيانات التالية:\n%s" % (template["name"], ex["instruction"])})
        msgs.append({"role": "assistant", "content": ex["output"]})
    data = "\n".join(f"- {k}: {v}" for k, v in fields.items() if str(v).strip())
    if notes.strip():
        data += "\n- ملاحظات إضافية: " + notes.strip()
    msgs.append({"role": "user", "content": "اكتب «%s» بالبيانات التالية:\n%s" % (template["name"], data or "(لا توجد بيانات؛ استخدم حقولًا بين أقواس مربعة)")})
    return msgs, examples, data


_NOTE_HEAD = re.compile(r"^\s*[#>*\-]*\s*\**\s*(ملاحظات?|ملاحظة هامة|تنبيه|توضيح|ملخص|شرح|ملحوظة)\b", re.M)


def clean_draft(text: str, doc_type: str = "letter", military: bool = False) -> str:
    """Remove what small models like to add after the document: notes, explanations, repeated data."""
    t = text.strip()
    m = _NOTE_HEAD.search(t)
    if m and m.start() > 40:
        t = t[:m.start()].rstrip()
    t = re.sub(r"\n[-_*]{3,}\s*$", "", t).strip()
    if doc_type == "record":
        # a record ends with «...لإخلاء المسؤولية.» or «...للعمل بموجبه.»
        end = re.search(r"(المسؤولية|بموجبه|لما يلزم)[^\n]*", t)
        if end:
            t = t[:end.end()].rstrip()
            if not t.endswith((".", "۔")):
                t += "."
    elif doc_type in ("letter", "letter_table") and military:
        end = re.search(r"والسلام عليكم[^\n]*", t)
        if end:
            t = t[:end.end()].rstrip()
    return t


def improve_messages(text: str, instruction: str):
    sys = system_prompt("مهمتك: تعديل النص حسب تعليمات المستخدم مع الحفاظ على المعنى والصيغة الرسمية. أعد النص المعدل فقط.")
    return [{"role": "system", "content": sys},
            {"role": "user", "content": "التعليمات: %s\n\nالنص:\n%s" % (instruction, text)}]


REPHRASE_MODES = {
    "formal": ("صياغة رسمية", "أعد صياغة النص بلغة عربية رسمية إدارية سليمة وواضحة."),
    "military": ("صياغة عسكرية", "أعد صياغة النص بأسلوب المراسلات العسكرية السعودية: موجز، مباشر، بعبارات مثل «نفيدكم» و«للاطلاع وإكمال اللازم» و«نأمل»، دون مبالغة."),
    "concise": ("اختصار", "اختصر النص إلى أقل عدد من الكلمات مع الإبقاء على كل المعلومات المهمة."),
    "expand": ("توسيع", "وسّع النص بجمل توضيحية مناسبة دون إضافة أي وقائع أو أرقام أو أسماء جديدة."),
    "correct": ("تصحيح لغوي وإملائي", "صحّح الأخطاء الإملائية والنحوية وعلامات الترقيم فقط، وغيّر أقل قدر ممكن من الكلمات."),
    "simple": ("تبسيط", "أعد كتابة النص بلغة بسيطة سهلة الفهم."),
    "bullets": ("نقاط مرتبة", "حوّل النص إلى نقاط مرتبة ومختصرة، كل نقطة في سطر يبدأ بشرطة."),
    "polite": ("أكثر لباقة", "أعد صياغة النص بأسلوب مهذب ولبق يناسب مخاطبة المسؤولين."),
    "options": ("ثلاث صيغ بديلة", "اكتب ثلاث صيغ بديلة مختلفة للنص، مرقّمة ١ و٢ و٣، كل صيغة في فقرة."),
}


def rephrase_messages(text: str, mode: str = "formal", extra: str = ""):
    title, how = REPHRASE_MODES.get(mode, REPHRASE_MODES["formal"])
    rules = ("قواعد إلزامية: احتفظ بكل الأسماء والأرقام والتواريخ والرتب وأرقام المراجع كما هي حرفيًا، "
             "واكتب الأرقام بالأرقام كما وردت (5 وليس خمسة). لا تضف اسم عائلة أو لقبًا أو جهة أو تاريخًا أو أي معلومة "
             "لم ترد في النص. لا تستخدم الأقواس المربعة ولا التنسيق (مثل **). لا تكتب مقدمة أو شرحًا؛ أعد النص الناتج فقط.")
    sys = system_prompt("مهمتك: %s %s %s" % (how, rules, ("تعليمات إضافية: " + extra) if extra else ""))
    return [{"role": "system", "content": sys}, {"role": "user", "content": text}]


_NUM_WORDS = {
    "1": ["واحد", "واحدة"], "2": ["اثنين", "اثنان", "اثنتين", "اثنتان", "يومين", "شهرين"], "3": ["ثلاثة", "ثلاث"],
    "4": ["أربعة", "اربعة", "أربع", "اربع"], "5": ["خمسة", "خمس"], "6": ["ستة", "ست"], "7": ["سبعة", "سبع"],
    "8": ["ثمانية", "ثماني", "ثمان"], "9": ["تسعة", "تسع"], "10": ["عشرة", "عشر"], "20": ["عشرين", "عشرون"],
    "30": ["ثلاثين", "ثلاثون"], "15": ["خمسة عشر", "خمس عشرة"], "12": ["اثني عشر", "اثنا عشر", "اثنتي عشرة"],
}


def restore_digits(out: str, keep: dict) -> str:
    """Put back numbers that the model spelled out in words (5 → «خمسة»), only for numbers from the source text."""
    from . import verify
    for v in keep.values():
        d = v.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
        if d not in _NUM_WORDS or not verify.missing_values(out, {"n": v}):
            continue
        for w in sorted(_NUM_WORDS[d], key=len, reverse=True):
            new, n = re.subn(r"(?<![ء-ي])" + w + r"(?![ء-ي])", v if w not in ("يومين", "شهرين") else v + " " + w[:-2].replace("ين", ""), out, count=1)
            if n:
                out = new
                break
    return out


_PROTECT = re.compile(r"[0-9٠-٩]+(?:\s*[/\-.]\s*[0-9٠-٩]+)*")


def protected_values(text: str) -> dict:
    """Numbers, dates and reference numbers that a rephrased text must keep."""
    vals = {}
    for m in _PROTECT.finditer(text):
        v = m.group(0).strip()
        if v and v not in vals.values():
            vals["رقم/تاريخ %d" % (len(vals) + 1)] = v
    return vals


# ------------------------------------------------------------------ structured outputs
SLIDES_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "subtitle": {"type": "string"},
        "slides": {"type": "array", "minItems": 1, "maxItems": 15, "items": {
            "type": "object",
            "properties": {"title": {"type": "string"},
                           "bullets": {"type": "array", "items": {"type": "string"}, "maxItems": 7},
                           "notes": {"type": "string"}},
            "required": ["title", "bullets"]}},
    },
    "required": ["title", "slides"],
}

TABLE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "columns": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 20},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}, "maxItems": 200},
    },
    "required": ["title", "columns", "rows"],
}

DESIGN_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "subtitle": {"type": "string"},
        "body": {"type": "string"},
        "footer": {"type": "string"},
        "color1": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
        "color2": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
        "accent": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
        "style": {"type": "string", "enum": ["gradient", "solid", "frame", "split", "certificate"]},
        "icon": {"type": "string", "enum": ["none", "star", "check", "calendar", "megaphone", "document", "heart", "trophy"]},
    },
    "required": ["title", "color1", "color2", "accent", "style"],
}


def slides_from(text: str, n: int = 6) -> dict:
    msgs = [{"role": "system", "content": system_prompt("حوّل المحتوى إلى عرض تقديمي احترافي بالعربية. كل شريحة: عنوان قصير و3-5 نقاط موجزة.")},
            {"role": "user", "content": "أنشئ عرضًا من حوالي %d شرائح عن/من المحتوى التالي:\n%s" % (n, text[:6000])}]
    return llm.complete_json(msgs, SLIDES_SCHEMA, max_tokens=2500)


def table_from(text: str) -> dict:
    msgs = [{"role": "system", "content": system_prompt("حوّل المحتوى إلى جدول بيانات منظم. استخرج القيم كما هي دون اختراع. كل صف بعدد الأعمدة نفسه.")},
            {"role": "user", "content": "أنشئ جدولًا من:\n" + text[:6000]}]
    data = llm.complete_json(msgs, TABLE_SCHEMA, max_tokens=3000)
    ncol = len(data.get("columns") or [])
    data["rows"] = [(list(r) + [""] * ncol)[:ncol] for r in data.get("rows", [])]
    return data


def design_from(prompt: str) -> dict:
    msgs = [{"role": "system", "content": system_prompt(
        "أنت مصمم جرافيك. حوّل وصف المستخدم إلى مواصفات تصميم: نص عنوان قصير وجذاب، عنوان فرعي، نص قصير، ألوان متناسقة بصيغة HEX، ونمط.")},
            {"role": "user", "content": prompt[:2000]}]
    return llm.complete_json(msgs, DESIGN_SCHEMA, max_tokens=600)


def extract_rows(dataset: dict, text: str) -> list[dict]:
    cols = dataset["columns"]
    schema = {
        "type": "object",
        "properties": {"rows": {"type": "array", "maxItems": 100, "items": {
            "type": "object", "properties": {c: {"type": "string"} for c in cols}, "required": cols}}},
        "required": ["rows"],
    }
    examples = db.best_examples("data:%d" % dataset["id"], text, k=2)
    guide = ("استخرج السجلات من النص إلى الأعمدة: %s. انسخ القيم كما وردت (الأسماء والأرقام والتواريخ) دون تخمين؛ "
             "اترك الحقل فارغًا إذا لم يوجد. سجل واحد لكل شخص/عنصر." % "، ".join(cols))
    if dataset.get("instructions"):
        guide += "\nتعليمات إضافية: " + dataset["instructions"]
    msgs = [{"role": "system", "content": system_prompt(guide)}]
    for ex in examples:
        msgs.append({"role": "user", "content": ex["instruction"][:3000]})
        msgs.append({"role": "assistant", "content": ex["output"][:3000]})
    msgs.append({"role": "user", "content": text[:8000]})
    data = llm.complete_json(msgs, schema, max_tokens=3000)
    rows = []
    for r in data.get("rows", []):
        row = {c: str(r.get(c, "") or "").strip() for c in cols}
        if any(row.values()):
            rows.append(row)
    return rows


def summarize_messages(title: str, text: str, mode: str = "summary"):
    tasks = {
        "summary": "لخّص المستند في نقاط رئيسية واضحة ثم خلاصة في سطرين.",
        "actions": "استخرج المطلوب والإجراءات والمواعيد والمسؤوليات من المستند في بنود.",
        "reply": "اقترح ردًا رسميًا مناسبًا على هذا المستند/الخطاب.",
        "fields": "استخرج البيانات الأساسية (الأسماء، الأرقام، التواريخ، الجهات، المبالغ) في قائمة منظمة.",
    }
    return [{"role": "system", "content": system_prompt(tasks.get(mode, tasks["summary"]))},
            {"role": "user", "content": "المستند «%s»:\n%s" % (title, text[:9000])}]
