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
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL DEFAULT 'editor',
  pin_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created REAL NOT NULL,
  last_login REAL
);
"""

_lock = threading.Lock()
STATE = {"locked": False, "fails": 0, "blocked_until": 0.0, "last_activity": time.time(), "user": None}
CLASSIFIED = ("سري", "سري للغاية")


def init():
    c = db.conn()
    c.executescript(SCHEMA)
    _migrate_users(c)
    c.commit()
    STATE["locked"] = has_pin()


# ------------------------------------------------------------------ audit trail
def current_user() -> dict | None:
    return STATE.get("user")


def audit(action: str, detail: str = "") -> None:
    try:
        u = STATE.get("user") or {}
        c = db.conn()
        c.execute("INSERT INTO audit(ts,action,detail,user) VALUES(?,?,?,?)",
                  (time.time(), action, (detail or "")[:500], u.get("name", "")))
        c.commit()
    except Exception:
        pass


def audit_list(limit: int = 300, q: str = "", since: float = 0, until: float = 0) -> list[dict]:
    sql, args, where = "SELECT * FROM audit", [], []
    if q:
        where.append("(action LIKE ? OR detail LIKE ? OR user LIKE ?)")
        args += ["%" + q + "%"] * 3
    if since:
        where.append("ts >= ?"); args.append(since)
    if until:
        where.append("ts < ?"); args.append(until)
    if where:
        sql += " WHERE " + " AND ".join(where)
    return db.rows_to_list(db.conn().execute(sql + " ORDER BY id DESC LIMIT ?", args + [limit]))


# ------------------------------------------------------------------ users (accounts with roles) and PIN lock
ROLES = {"admin": "مسؤول", "editor": "محرر", "viewer": "اطلاع فقط"}
_AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _hash(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000).hex()


def _norm_pin(pin) -> str:
    return str(pin or "").translate(_AR).strip()


def _valid_pin(pin: str) -> str:
    pin = _norm_pin(pin)
    if not re.fullmatch(r"[0-9]{4,12}", pin):
        raise ValueError("الرمز يجب أن يكون من 4 إلى 12 رقمًا.")
    return pin


def _migrate_users(c) -> None:
    cols = {r[1] for r in c.execute("PRAGMA table_info(audit)")}
    if "user" not in cols:
        c.execute("ALTER TABLE audit ADD COLUMN user TEXT NOT NULL DEFAULT ''")
    # a single PIN from older versions becomes the first administrator
    if not c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        h = db.get_setting("lock_pin_hash", "")
        if h:
            c.execute("INSERT INTO users(name,role,pin_hash,salt,created) VALUES(?,?,?,?,?)",
                      ("المسؤول", "admin", h, db.get_setting("lock_pin_salt", "") or "00", time.time()))
            db.set_setting("lock_pin_hash", "")


def users(include_inactive: bool = True) -> list[dict]:
    rows = db.rows_to_list(db.conn().execute(
        "SELECT id,name,role,active,created,last_login FROM users ORDER BY role='admin' DESC, name"))
    for r in rows:
        r["role_label"] = ROLES.get(r["role"], r["role"])
    return [r for r in rows if include_inactive or r["active"]]


def login_list() -> list[dict]:
    return [{"id": u["id"], "name": u["name"]} for u in users(False)]


def _user(uid: int) -> dict:
    r = db.conn().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not r:
        raise ValueError("المستخدم غير موجود.")
    return dict(r)


def _admins() -> int:
    return db.conn().execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]


def has_pin() -> bool:
    """True when at least one account exists (the app then asks who is using it)."""
    return bool(db.conn().execute("SELECT 1 FROM users WHERE active=1 LIMIT 1").fetchone())


def role() -> str:
    if not has_pin():
        return "admin"
    u = STATE.get("user")
    return u["role"] if u else ""


def add_user(name: str, role_: str, pin: str) -> dict:
    name = (name or "").strip()
    if not name or len(name) > 60:
        raise ValueError("اكتب اسم المستخدم (حتى 60 حرفًا).")
    if role_ not in ROLES:
        raise ValueError("صلاحية غير معروفة.")
    first = not has_pin()
    if first:
        role_ = "admin"
    pin = _valid_pin(pin)
    salt = os.urandom(16)
    c = db.conn()
    try:
        cur = c.execute("INSERT INTO users(name,role,pin_hash,salt,created) VALUES(?,?,?,?,?)",
                        (name, role_, _hash(pin, salt), salt.hex(), time.time()))
    except Exception:
        c.rollback()
        raise ValueError("يوجد مستخدم بهذا الاسم.")
    c.commit()
    u = {"id": cur.lastrowid, "name": name, "role": role_}
    if first:
        STATE.update(user=u, locked=False)
    audit("إضافة مستخدم", "%s (%s)" % (name, ROLES[role_]))
    return u


def update_user(uid: int, name: str | None = None, role_: str | None = None, pin: str | None = None,
                active: bool | None = None) -> dict:
    u = _user(uid)
    c = db.conn()
    try:
        _apply_user_changes(c, u, uid, name, role_, pin, active)
    except Exception:
        c.rollback()
        raise
    c.commit()
    audit("تعديل مستخدم", u["name"])
    cur = STATE.get("user")
    if cur and cur["id"] == uid:
        nu = _user(uid)
        STATE["user"] = {"id": uid, "name": nu["name"], "role": nu["role"]}
    return {"ok": True}


def _apply_user_changes(c, u, uid, name, role_, pin, active) -> None:
    if pin:
        pin = _valid_pin(pin)
    if role_ is not None and role_ != u["role"]:
        if role_ not in ROLES:
            raise ValueError("صلاحية غير معروفة.")
        if u["role"] == "admin" and _admins() <= 1:
            raise ValueError("لا يمكن تغيير صلاحية آخر مسؤول.")
        c.execute("UPDATE users SET role=? WHERE id=?", (role_, uid))
    if active is not None and bool(active) != bool(u["active"]):
        if not active and u["role"] == "admin" and _admins() <= 1:
            raise ValueError("لا يمكن إيقاف آخر مسؤول.")
        c.execute("UPDATE users SET active=? WHERE id=?", (1 if active else 0, uid))
    if name and name.strip():
        try:
            c.execute("UPDATE users SET name=? WHERE id=?", (name.strip()[:60], uid))
        except Exception:
            raise ValueError("يوجد مستخدم بهذا الاسم.")
    if pin:
        salt = os.urandom(16)
        c.execute("UPDATE users SET pin_hash=?, salt=? WHERE id=?", (_hash(pin, salt), salt.hex(), uid))


def delete_user(uid: int) -> None:
    u = _user(uid)
    cur = STATE.get("user")
    if cur and cur["id"] == uid:
        raise ValueError("لا يمكنك حذف حسابك وأنت مسجّل به.")
    if u["role"] == "admin" and _admins() <= 1:
        raise ValueError("لا يمكن حذف آخر مسؤول.")
    db.conn().execute("DELETE FROM users WHERE id=?", (uid,))
    db.conn().commit()
    audit("حذف مستخدم", u["name"])


def _check_user_pin(u: dict, pin) -> bool:
    salt = bytes.fromhex(u["salt"] or "00")
    return hmac.compare_digest(_hash(_norm_pin(pin), salt), u["pin_hash"])


def check_pin(pin: str) -> bool:
    """Confirms the PIN of whoever is using the app now (always true when there are no accounts)."""
    if not has_pin():
        return True
    cur = STATE.get("user")
    return bool(cur) and _check_user_pin(_user(cur["id"]), pin)


def set_pin(pin: str, old_pin: str = "") -> None:
    """With no accounts, creates the first administrator; otherwise changes the current user's PIN."""
    if not has_pin():
        add_user("المسؤول", "admin", pin)
        return
    cur = STATE.get("user")
    if not cur or not check_pin(old_pin):
        raise PermissionError("الرمز الحالي غير صحيح.")
    update_user(cur["id"], pin=pin)
    audit("تغيير رمز الدخول")


def remove_pin(pin: str) -> None:
    if not check_pin(pin):
        raise PermissionError("الرمز غير صحيح.")
    if len(users()) > 1:
        raise ValueError("احذف المستخدمين الآخرين أولًا من «المستخدمون والصلاحيات».")
    if role() != "admin":
        raise PermissionError("هذا الإجراء للمسؤول فقط.")
    audit("إزالة رمز القفل")
    db.conn().execute("DELETE FROM users")
    db.conn().commit()
    STATE.update(locked=False, user=None)


def unlock(pin: str, user_id: int | None = None) -> bool:
    with _lock:
        now = time.time()
        if now < STATE["blocked_until"]:
            raise PermissionError("محاولات كثيرة خاطئة. انتظر %d ثانية." % int(STATE["blocked_until"] - now))
        cands = users(False)
        if user_id:
            cands = [u for u in cands if u["id"] == int(user_id)]
        elif len(cands) > 1:
            raise ValueError("اختر اسم المستخدم.")
        for c in cands:
            full = _user(c["id"])
            if _check_user_pin(full, pin):
                STATE.update(locked=False, fails=0, last_activity=now,
                             user={"id": full["id"], "name": full["name"], "role": full["role"]})
                db.conn().execute("UPDATE users SET last_login=? WHERE id=?", (now, full["id"]))
                db.conn().commit()
                audit("فتح القفل", full["name"])
                return True
        STATE["fails"] += 1
        STATE["user"] = None
        audit("محاولة دخول خاطئة", "%s — عدد المحاولات: %d" % (cands[0]["name"] if len(cands) == 1 else "", STATE["fails"]))
        if STATE["fails"] >= 5:
            STATE["blocked_until"] = now + 60
            STATE["fails"] = 0
        return False


def lock() -> None:
    if has_pin():
        audit("قفل التطبيق / تبديل المستخدم")
        STATE.update(locked=True, user=None)


def touch() -> None:
    STATE["last_activity"] = time.time()


def auto_lock_tick() -> None:
    minutes = int(db.get_setting("auto_lock_min", 0) or 0)
    if minutes and has_pin() and not STATE["locked"] and time.time() - STATE["last_activity"] > minutes * 60:
        audit("قفل تلقائي", "بعد %d دقيقة من عدم الاستخدام" % minutes)
        STATE.update(locked=True, user=None)


# what each role may do (the server checks every request against this)
_VIEWER_POST = re.compile(r"^/(unlock|lock|activity|ping|quit|network/check|rephrase|text/improve|open|reveal|chats|"
                          r"chats/\d+/send|items/\d+/ask|recognize/(upload|path|item/\d+)|reports/build|ocr/text|"
                          r"security/pin|security/redact)$")
_ADMIN_ONLY = re.compile(r"^/(users(/.*)?|security/encryption|network/policy|restore(/.*)?|backup|transfer(/.*)?|"
                         r"models/(pick|select)|device/folders|branding/.*|engine/(start|restart))$")


ADMIN_SETTINGS = {"auto_lock_min", "allow_classified_ai", "strict_mode", "network_policy"}


def permission_error(method: str, sub: str) -> str:
    r = role()
    if r == "admin" or not r:
        return ""
    if method != "GET" and _ADMIN_ONLY.match(sub):
        return "هذا الإجراء للمسؤول فقط."
    if method == "GET" and sub in ("/users",):
        return "هذا الإجراء للمسؤول فقط."
    if r == "viewer" and method != "GET" and not _VIEWER_POST.match(sub):
        return "صلاحيتك «اطلاع فقط» لا تسمح بهذا الإجراء."
    return ""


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
