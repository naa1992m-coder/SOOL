"""Accuracy checks: every number and date the model writes must come from the sources or the user.

Small language models sometimes invent figures. These checks compare the facts in
an answer with the text it was allowed to use, and list anything that cannot be found.
"""
import re

from .textnorm import normalize

_D = r"[0-9٠-٩۰-۹]"
_DATE = re.compile(_D + r"{1,4}\s*[/\-.]\s*" + _D + r"{1,2}\s*[/\-.]\s*" + _D + r"{1,4}")
_NUM = re.compile(r"(?<![0-9٠-٩۰-۹/])" + _D + r"[0-9٠-٩۰-۹,٬.]*(?![0-9٠-٩۰-۹/])")
_TO_EN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_WORD = re.compile(r"[ء-ي]{3,}")


def _n(s: str) -> str:
    return s.translate(_TO_EN)


def _date_key(s: str) -> str:
    parts = [p.lstrip("0") or "0" for p in re.split(r"\s*[/\-.]\s*", _n(s))]
    return "/".join(parts)


def facts(text: str) -> dict:
    """Dates and numbers (2+ digits) in a text, normalised."""
    t = _n(text)
    dates = {_date_key(m.group(0)) for m in _DATE.finditer(t)}
    no_dates = _DATE.sub(" ", t)
    nums = set()
    for m in _NUM.finditer(no_dates):
        v = m.group(0).rstrip(".,").replace(",", "")
        if len(v.replace(".", "")) >= 2:
            nums.add(v)
    return {"dates": dates, "numbers": nums}


def check(answer: str, *allowed_texts: str) -> dict:
    """Facts in the answer that do not appear in any allowed text."""
    a = facts(answer)
    pool = "\n".join(t for t in allowed_texts if t)
    p = facts(pool)
    pool_n = _n(pool).replace(",", "")
    bad_dates = sorted(d for d in a["dates"] if d not in p["dates"])
    bad_nums = sorted(n for n in a["numbers"] if n not in p["numbers"] and n not in pool_n)
    total = len(a["dates"]) + len(a["numbers"])
    return {"checked": total, "unverified": bad_dates + bad_nums, "ok": not (bad_dates or bad_nums)}


def missing_values(draft: str, values: dict) -> list[str]:
    """Given values (names, numbers, dates…) that the draft left out."""
    dn = normalize(_n(draft))
    d_dates = {_date_key(x) for x in _DATE.findall(_n(draft))}
    miss = []
    for label, v in values.items():
        v = str(v or "").strip()
        if not v:
            continue
        if re.fullmatch(r"[0-9٠-٩۰-۹]", v):   # a single digit must stand alone (5 days, not «خمسة»)
            if not re.search(r"(?<![0-9/\-.])" + _n(v) + r"(?![0-9/\-.])", _n(draft)):
                miss.append(f"{label}: {v}")
            continue
        if len(v) < 2:
            continue
        vn = normalize(_n(v))
        if _DATE.fullmatch(_n(v).strip().rstrip("هـ").strip()):
            if _date_key(v.rstrip("هـ")) not in d_dates:
                miss.append(f"{label}: {v}")
            continue
        if re.fullmatch(r"[0-9.,/\- ]+", vn):
            if vn.replace(",", "") not in dn.replace(",", ""):
                miss.append(f"{label}: {v}")
            continue
        words = _WORD.findall(vn)
        if not words:
            continue
        present = sum(1 for w in words if w in dn)
        if present / len(words) < 0.6 and len(" ".join(words)) <= 60:
            miss.append(f"{label}: {v}")
    return miss
