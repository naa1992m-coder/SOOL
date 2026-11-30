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


def fix_visual_arabic(text: str) -> str:
    """PDFs often store Arabic as reversed presentation forms; convert lines back to logical text."""
    if not text or not _PRES.search(text):
        return text
    out = []
    for line in text.split("\n"):
        letters = [c for c in line if not c.isspace()]
        if letters and len(_PRES.findall(line)) / len(letters) > 0.3:
            # glyphs are kept per word but the words come out in visual (left-to-right) order
            line = " ".join(reversed(unicodedata.normalize("NFKC", line).split()))
        out.append(line)
    return "\n".join(out)
