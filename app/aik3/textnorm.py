"""Arabic-aware text normalisation used for indexing and searching."""
import re
import unicodedata

_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_MAP = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
})
_WORD = re.compile(r"[0-9A-Za-zء-ي٠-٩۰-۹]+")
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")

STOPWORDS = {
    "في", "من", "الي", "علي", "عن", "مع", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي",
    "ان", "او", "ثم", "كل", "ما", "لا", "هل", "كيف", "لماذا", "متي", "اين", "هو", "هي",
    "انا", "نحن", "انت", "لي", "لك", "له", "لها", "قد", "كان", "كانت", "يكون", "اريد",
    "ابغي", "ابي", "لو", "عند", "بعد", "قبل", "حتي", "اذا", "the", "and", "or", "of", "to",
    "a", "an", "in", "is", "for", "on", "with",
}


def normalize(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _TASHKEEL.sub("", text)
    return text.translate(_MAP).lower()


def stem(word: str) -> str:
    for p in _PREFIXES:
        if word.startswith(p) and len(word) - len(p) >= 2:
            return word[len(p):]
    return word


def index_text(text: str) -> str:
    """Text as stored in the full-text index: normalised, plus light-stemmed forms."""
    norm = normalize(text)
    words = _WORD.findall(norm)
    extra = [stem(w) for w in words if stem(w) != w]
    return norm + ("\n" + " ".join(extra) if extra else "")


def query_terms(text: str) -> list[str]:
    words = _WORD.findall(normalize(text))
    terms: list[str] = []
    for w in words:
        s = stem(w)
        if s in STOPWORDS or w in STOPWORDS or len(s) < 2:
            continue
        if s not in terms:
            terms.append(s)
    return terms[:24]


def fts_query(text: str, mode: str = "or") -> str:
    terms = query_terms(text)
    if not terms:
        return ""
    quoted = ['"%s"*' % t.replace('"', "") for t in terms]
    return (" AND " if mode == "and" else " OR ").join(quoted)


_PRES = re.compile(r"[\uFB50-\uFDFF\uFE70-\uFEFF]")


# some PDF fonts emit U+01C4 «Ǆ» (or, after NFKC, "DŽ") for the «ل» of a lam ligature, and U+01C2 «ǂ» for «لا»
_AR_CH = "\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF"
_LAM_GLYPH = re.compile(r"(?<=[%s])(?:\u01C4|D\u017D)|(?:\u01C4|D\u017D)(?=[%s])" % (_AR_CH, _AR_CH))
_LAMALEF_GLYPH = re.compile(r"(?<=[%s])\u01C2|\u01C2(?=[%s])" % (_AR_CH, _AR_CH))
_AR_RUN = re.compile(r"[\u0621-\u064A\u064B-\u065F\u0670\uE001-\uE004]+")
# lam-alef ligatures are one glyph in logical order: keep them whole while word letters are reversed
_LAMALEF = {"\uFEF5": "\uE001", "\uFEF6": "\uE001", "\uFEF7": "\uE002", "\uFEF8": "\uE002",
            "\uFEF9": "\uE003", "\uFEFA": "\uE003", "\uFEFB": "\uE004", "\uFEFC": "\uE004"}
_LAMALEF_OUT = {"\uE001": "لآ", "\uE002": "لأ", "\uE003": "لإ", "\uE004": "لا"}
_AR_WORD = re.compile(r"[\u0621-\u064A]{2,}")


def _reversed_letters_score(text: str) -> tuple[int, int]:
    """(signs of letters stored backwards, signs of normal order) over Arabic words.
    Backwards: a word starting with ة/ى or ending with «لا» (a reversed «ال»); normal: the opposite."""
    bad = good = 0
    for w in _AR_WORD.findall(text):
        if w[0] in "ةى" or (len(w) > 3 and w.endswith("لا")):
            bad += 1
        if w[-1] in "ةى" or (len(w) > 3 and w.startswith("ال")):
            good += 1
    return bad, good


def fix_visual_arabic(text: str) -> str:
    """PDFs often store Arabic in visual order: as reversed presentation forms (words in reverse order),
    or with the letters of each word reversed (also after the presentation forms are normalised).
    Convert such text back to logical order."""
    if not text:
        return text
    text = _LAM_GLYPH.sub("ل", text)
    if _PRES.search(text):
        out = []
        for line in text.split("\n"):
            letters = [c for c in line if not c.isspace()]
            if letters and len(_PRES.findall(line)) / len(letters) > 0.3:
                # glyphs are kept per word but the words come out in visual (left-to-right) order
                line = "".join(_LAMALEF.get(c, c) for c in line)
                line = " ".join(reversed(_LAM_GLYPH.sub("ل", unicodedata.normalize("NFKC", line)).split()))
            out.append(line)
        text = "\n".join(out)
    bad, good = _reversed_letters_score(text)
    if bad >= 2 and bad > 2 * good:
        text = _LAMALEF_GLYPH.sub("ال", text)          # stored backwards: reversed below
        text = _AR_RUN.sub(lambda m: m.group(0)[::-1], text)
    for k, v in _LAMALEF_OUT.items():
        text = text.replace(k, v)
    return text
