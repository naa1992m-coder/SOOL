"""Backup and restore of everything the user built: library, forms, templates, memory, settings, logos.

A backup is a zip (optionally encrypted with a password) that can be restored on another
computer. Restoring is staged and applied at the next start, before the database opens,
and absolute paths from the old computer are rewritten to the new data folder.
"""
import base64
import json
import os
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path

from . import config, db

MAGIC = b"AIK3BK1\n"
INCLUDE_DIRS = ("files", "forms", "branding", "briefings", "uploads", "scans", "models")
SKIP_PARTS = {"_tiles", "_icons"}
PENDING = "restore-pending.zip"


# ------------------------------------------------------------------ encryption (optional password)
def _fernet(password: str, salt: bytes):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=390_000)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8"))))


MAGIC2 = b"AIK3BK2\n"   # AES-256-GCM, key from PBKDF2-HMAC-SHA256 (600,000 iterations)
KDF_ITERATIONS = 600_000


def _key256(password: str, salt: bytes, iterations: int = KDF_ITERATIONS) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations).derive(password.encode("utf-8"))


def _encrypt(data: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = os.urandom(16), os.urandom(12)
    return MAGIC2 + salt + nonce + AESGCM(_key256(password, salt)).encrypt(nonce, data, MAGIC2)


def _decrypt(blob: bytes, password: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.fernet import InvalidToken
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        if blob.startswith(MAGIC2):
            o = len(MAGIC2)
            salt, nonce, ct = blob[o:o + 16], blob[o + 16:o + 28], blob[o + 28:]
            return AESGCM(_key256(password, salt)).decrypt(nonce, ct, MAGIC2)
        salt, token = blob[len(MAGIC):len(MAGIC) + 16], blob[len(MAGIC) + 16:]   # older backups (v0.13)
        return _fernet(password, salt).decrypt(token)
    except (InvalidTag, InvalidToken):
        raise PermissionError("كلمة مرور النسخة الاحتياطية غير صحيحة.")


# ------------------------------------------------------------------ backup
def create(password: str = "", include_models: bool = False) -> Path:
    config.ensure_dirs()
    stamp = time.strftime("%Y-%m-%d %H%M")
    snap = config.DATA_DIR / "backup-snapshot.db"
    dst = sqlite3.connect(str(snap))
    db.conn().backup(dst)
    dst.close()
    tmp = config.DATA_DIR / "backup-tmp.zip"
    manifest = {"product": "AIK3", "version": config.VERSION, "created": time.time(),
                "data_dir": str(config.DATA_DIR), "encrypted": bool(password)}
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        z.write(snap, "aik3.db")
        for name in INCLUDE_DIRS:
            if name == "models" and not include_models:
                continue
            base = config.DATA_DIR / name
            if not base.is_dir():
                continue
            for p in base.rglob("*"):
                if p.is_file() and not (set(p.relative_to(config.DATA_DIR).parts) & SKIP_PARTS):
                    z.write(p, p.relative_to(config.DATA_DIR).as_posix())
    snap.unlink()
    if password:
        out = config.OUTPUT_DIR / f"نسخة احتياطية AIK3 {stamp} (محمية).aik3backup"
        out.write_bytes(_encrypt(tmp.read_bytes(), password))
        tmp.unlink()
    else:
        out = config.OUTPUT_DIR / f"نسخة احتياطية AIK3 {stamp}.zip"
        shutil.move(str(tmp), out)
    return out


# ------------------------------------------------------------------ restore (staged)
def stage(blob: bytes, password: str = "") -> dict:
    """Checks a backup and keeps it for the next start. Returns its manifest."""
    if blob.startswith(MAGIC) or blob.startswith(MAGIC2):
        if not password:
            raise PermissionError("هذه نسخة محمية بكلمة مرور. أدخل كلمة المرور.")
        blob = _decrypt(blob, password)
    import io
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = set(z.namelist())
            if "aik3.db" not in names or "manifest.json" not in names:
                raise ValueError("الملف ليس نسخة احتياطية من ك3.")
            manifest = json.loads(z.read("manifest.json").decode("utf-8"))
            for n in names:   # no absolute paths or parent references inside the archive
                if n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n:
                    raise ValueError("النسخة الاحتياطية تحتوي مسارات غير صالحة.")
    except zipfile.BadZipFile:
        raise ValueError("الملف تالف أو ليس نسخة احتياطية من ك3.")
    if manifest.get("product") != "AIK3":
        raise ValueError("الملف ليس نسخة احتياطية من ك3.")
    (config.DATA_DIR / PENDING).write_bytes(blob)
    return manifest


def pending() -> bool:
    return (config.DATA_DIR / PENDING).is_file()


def apply_pending() -> str | None:
    """Called at start-up, before the database is opened."""
    src = config.DATA_DIR / PENDING
    if not src.is_file():
        return None
    keep = config.DATA_DIR / ("before-restore-" + time.strftime("%Y%m%d-%H%M%S"))
    keep.mkdir(parents=True, exist_ok=True)
    for name in ("aik3.db", "aik3.db-wal", "aik3.db-shm") + INCLUDE_DIRS:
        p = config.DATA_DIR / name
        if p.exists():
            shutil.move(str(p), keep / name)
    with zipfile.ZipFile(src) as z:
        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
        for info in z.infolist():
            if info.filename == "manifest.json":
                continue
            target = (config.DATA_DIR / info.filename).resolve()
            if config.DATA_DIR.resolve() not in target.parents:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as fsrc, open(target, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst)
    src.unlink()
    old = manifest.get("data_dir") or ""
    new = str(config.DATA_DIR)
    if old and old != new:
        _rewrite_paths(config.DATA_DIR / "aik3.db", old, new)
    return str(keep)


def _rewrite_paths(db_path: Path, old: str, new: str) -> None:
    """Point stored absolute paths at this computer's data folder (plain and JSON-escaped forms)."""
    c = sqlite3.connect(str(db_path))
    pairs = [(old, new), (json.dumps(old)[1:-1], json.dumps(new)[1:-1])]
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'")]
    for t in tables:
        if "_fts" in t:
            continue
        for col in c.execute(f'PRAGMA table_info("{t}")').fetchall():
            if (col[2] or "").upper() not in ("TEXT", ""):
                continue
            for a, b in pairs:
                if a == b:
                    continue
                c.execute(f'UPDATE "{t}" SET "{col[1]}" = REPLACE("{col[1]}", ?, ?) WHERE instr("{col[1]}", ?) > 0', (a, b, a))
    c.commit()
    c.close()
