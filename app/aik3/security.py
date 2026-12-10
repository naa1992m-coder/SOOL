"""Confidentiality: PIN lock, action log (audit trail), masking of personal identifiers."""
import hashlib
import hmac
import os
import re
import threading
import time

from . import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY,
  ts REAL NOT NULL,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
"""

_lock = threading.Lock()
STATE = {"locked": False, "fails": 0, "blocked_until": 0.0, "last_activity": time.time()}
CLASSIFIED = ("سري", "سري للغاية")


def init():
    c = db.conn()
    c.executescript(SCHEMA)
    c.commit()
    STATE["locked"] = has_pin()


# ------------------------------------------------------------------ audit trail
def audit(action: str, detail: str = "") -> None:
    try:
        c = db.conn()
        c.execute("INSERT INTO audit(ts,action,detail) VALUES(?,?,?)", (time.time(), action, (detail or "")[:500]))
        c.commit()
    except Exception:
        pass


def audit_list(limit: int = 300, q: str = "") -> list[dict]:
    sql, args = "SELECT * FROM audit", []
    if q:
        sql += " WHERE action LIKE ? OR detail LIKE ?"
        args += ["%" + q + "%", "%" + q + "%"]
    return db.rows_to_list(db.conn().execute(sql + " ORDER BY id DESC LIMIT ?", args + [limit]))


# ------------------------------------------------------------------ PIN lock
def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000).hex()


def has_pin() -> bool:
    return bool(db.get_setting("lock_pin_hash", ""))


def set_pin(pin: str, old_pin: str = "") -> None:
    pin = (pin or "").strip()
    if has_pin() and not check_pin(old_pin):
        raise PermissionError("الرمز الحالي غير صحيح.")
    if not re.fullmatch(r"[0-9]{4,12}", pin.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))):
        raise ValueError("الرمز يجب أن يكون من 4 إلى 12 رقمًا.")
    salt = os.urandom(16)
    db.set_setting("lock_pin_salt", salt.hex())
    db.set_setting("lock_pin_hash", _hash(pin.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")), salt))
    audit("تعيين رمز القفل")


def remove_pin(pin: str) -> None:
    if not check_pin(pin):
        raise PermissionError("الرمز غير صحيح.")
    db.set_setting("lock_pin_hash", "")
    STATE["locked"] = False
    audit("إزالة رمز القفل")


def check_pin(pin: str) -> bool:
    h = db.get_setting("lock_pin_hash", "")
    if not h:
        return True
    salt = bytes.fromhex(db.get_setting("lock_pin_salt", "") or "00")
    pin = (pin or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).strip()
    return hmac.compare_digest(_hash(pin, salt), h)


def unlock(pin: str) -> bool:
    with _lock:
        now = time.time()
        if now < STATE["blocked_until"]:
            raise PermissionError("محاولات كثيرة خاطئة. انتظر %d ثانية." % int(STATE["blocked_until"] - now))
        if check_pin(pin):
            STATE.update(locked=False, fails=0, last_activity=now)
            audit("فتح القفل")
            return True
        STATE["fails"] += 1
        audit("محاولة فتح خاطئة", "عدد المحاولات: %d" % STATE["fails"])
        if STATE["fails"] >= 5:
            STATE["blocked_until"] = now + 60
            STATE["fails"] = 0
        return False


def lock() -> None:
    if has_pin():
        STATE["locked"] = True
        audit("قفل التطبيق")


def touch() -> None:
    STATE["last_activity"] = time.time()


def auto_lock_tick() -> None:
    minutes = int(db.get_setting("auto_lock_min", 0) or 0)
    if minutes and has_pin() and not STATE["locked"] and time.time() - STATE["last_activity"] > minutes * 60:
        STATE["locked"] = True
        audit("قفل تلقائي", "بعد %d دقيقة من عدم الاستخدام" % minutes)


# ------------------------------------------------------------------ masking (redaction)
_D = r"[0-9٠-٩]"
PATTERNS = {
    "national_id": ("رقم الهوية / السجل المدني", re.compile(r"(?<![0-9٠-٩])[12١٢]" + _D + r"{9}(?![0-9٠-٩])")),
    "phone": ("رقم الجوال", re.compile(r"(?<![0-9٠-٩])(?:\+?966|00966|0|٠)?[5٥]" + _D + r"{8}(?![0-9٠-٩])")),
    "iban": ("رقم الآيبان", re.compile(r"\bSA\d{2}[ ]?(?:\d{4}[ ]?){4}\d{2,4}\b", re.I)),
    "email": ("البريد الإلكتروني", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    "military_no": ("الرقم العسكري (6–7 أرقام)", re.compile(r"(?<![0-9٠-٩/])" + _D + r"{6,7}(?![0-9٠-٩/])")),
}


def _mask(value: str) -> str:
    keep = 2 if len(value) > 6 else 1
    out, seen = [], 0
    digits = sum(ch.isdigit() for ch in value)
    for ch in value:
        if ch.isdigit():
            seen += 1
            out.append(ch if seen > digits - keep else "•")
        else:
            out.append(ch if not ch.isalnum() else "•")
    return "".join(out)


def find_sensitive(text: str, kinds: list[str]) -> list[tuple[str, str]]:
    """[(kind, value)] in order of appearance, longest kinds first to avoid partial overlaps."""
    found, taken = [], []
    for k in ("iban", "email", "national_id", "phone", "military_no"):
        if k not in kinds:
            continue
        for m in PATTERNS[k][1].finditer(text):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((k, m.group(0)))
    return found


def redact_text(text: str, kinds: list[str]) -> tuple[str, dict]:
    counts: dict[str, int] = {}
    for k, v in find_sensitive(text, kinds):
        text = text.replace(v, _mask(v))
        counts[k] = counts.get(k, 0) + 1
    return text, counts


def redact_docx(src: str, dst: str, kinds: list[str]) -> dict:
    import docx
    from .forms import _iter_paragraphs, _replace_in_paragraph
    d = docx.Document(src)
    counts: dict[str, int] = {}
    for p in _iter_paragraphs(d):
        for k, v in find_sensitive(p.text, kinds):
            if _replace_in_paragraph(p, v, _mask(v)):
                counts[k] = counts.get(k, 0) + 1
    d.core_properties.author = ""
    d.core_properties.last_modified_by = ""
    d.save(dst)
    return counts


def is_classified(item: dict) -> bool:
    return (item.get("classification") or "") in CLASSIFIED


def detect_classification(text: str) -> str:
    """Reads the classification marking printed on a document (top lines)."""
    head = "\n".join(text.splitlines()[:25])
    if re.search(r"سري\s*للغاية", head):
        return "سري للغاية"
    if re.search(r"(^|\n|/|\s)سري(\s*/|\s*$|\n)", head):
        return "سري"
    if re.search(r"(^|\s)محدود(\s|/|$)", head):
        return "محدود"
    return ""


# ------------------------------------------------------------------ data-at-rest encryption (Windows EFS)
FILE_ATTRIBUTE_ENCRYPTED = 0x4000


def _enc_dirs():
    from . import config
    return [config.DATA_DIR, config.OUTPUT_DIR]


def _is_encrypted(p) -> bool:
    try:
        return bool(getattr(os.stat(p), "st_file_attributes", 0) & FILE_ATTRIBUTE_ENCRYPTED)
    except OSError:
        return False


def encryption_status() -> dict:
    from . import config
    import json
    res = {}
    try:
        res = json.loads((config.DATA_DIR / "encrypt-result.json").read_text("utf-8"))
    except (OSError, ValueError):
        pass
    pending = (config.DATA_DIR / "encrypt-pending.txt")
    return {"supported": config.IS_WINDOWS, "encrypted": all(_is_encrypted(d) for d in _enc_dirs() if d.exists()),
            "pending": pending.read_text("utf-8").strip() if pending.exists() else "", "last": res,
            "folders": [str(d) for d in _enc_dirs()]}


def request_encryption(enable: bool) -> dict:
    """Encryption is applied at the next start, before the database is opened (open files cannot be encrypted)."""
    from . import config
    if not config.IS_WINDOWS:
        raise RuntimeError("التشفير عبر نظام الملفات متاح على ويندوز فقط.")
    (config.DATA_DIR / "encrypt-pending.txt").write_text("on" if enable else "off", "utf-8")
    audit("طلب تشفير بيانات التطبيق" if enable else "طلب إلغاء تشفير بيانات التطبيق")
    return {**encryption_status(), "message": "سيُطبَّق عند إعادة تشغيل التطبيق. أغلق التطبيق ثم افتحه."}


def apply_pending_encryption() -> None:
    from . import config
    import json
    import subprocess
    flag = config.DATA_DIR / "encrypt-pending.txt"
    if not flag.exists() or not config.IS_WINDOWS:
        return
    mode = flag.read_text("utf-8").strip()
    flag.unlink()
    out = {"mode": mode, "ts": time.time(), "ok": True, "errors": []}
    for d in _enc_dirs():
        d.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run(["cipher", "/e" if mode == "on" else "/d", "/s:" + str(d), "/a", "/i", "/q"],
                               capture_output=True, timeout=1800, creationflags=0x08000000)
            if r.returncode != 0 or (mode == "on" and not _is_encrypted(d)):
                out["ok"] = False
                out["errors"].append("%s: %s" % (d, (r.stdout or b"").decode("mbcs", "replace")[-300:].strip()
                                                 or "نظام الملفات لا يدعم التشفير (مثل الفلاشات بنظام FAT) أو نسخة ويندوز Home"))
        except Exception as e:
            out["ok"] = False
            out["errors"].append("%s: %s" % (d, e))
    (config.DATA_DIR / "encrypt-result.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
