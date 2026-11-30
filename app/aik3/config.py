"""Paths and constants for AIK3."""
import os
import sys
from pathlib import Path

APP_NAME = "AIK3"
APP_TITLE = "ai ك3 — المساعد الذكي والمكتبة"
COPYRIGHT_OWNER = "ناصر مشيخي"
COPYRIGHT = "© 2026 ناصر مشيخي — جميع الحقوق محفوظة"
VERSION = "0.11.0"

IS_WINDOWS = sys.platform.startswith("win")

# app/ directory (contains app.py, aik3/, web/)
APP_DIR = Path(__file__).resolve().parent.parent
# installation root (contains Python/, runtime/, models/, app/)
INSTALL_DIR = APP_DIR.parent
WEB_DIR = APP_DIR / "web"


def _data_dir() -> Path:
    env = os.environ.get("AIK3_DATA")
    if env:
        return Path(env)
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_NAME
    return Path.home() / ".aik3"


def _output_dir() -> Path:
    env = os.environ.get("AIK3_OUTPUT")
    if env:
        return Path(env)
    docs = Path.home() / "Documents"
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (My Documents)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                docs = Path(buf.value)
        except Exception:
            pass
    return docs / "AIK3"


DATA_DIR = _data_dir()
FILES_DIR = DATA_DIR / "files"          # copies of imported documents
SCANS_DIR = DATA_DIR / "scans"
LOG_DIR = DATA_DIR / "logs"
BRANDING_DIR = DATA_DIR / "branding"
ORG_LOGO = BRANDING_DIR / "org_logo.png"   # the user's own emblem; stays on this computer
ORG_LOGO2 = BRANDING_DIR / "org_logo2.png"  # optional second logo (e.g. the parent ministry)
DB_PATH = DATA_DIR / "aik3.db"
OUTPUT_DIR = _output_dir()              # generated Word / PowerPoint / Excel / images


def ensure_dirs() -> None:
    for d in (DATA_DIR, FILES_DIR, SCANS_DIR, LOG_DIR, OUTPUT_DIR, BRANDING_DIR):
        d.mkdir(parents=True, exist_ok=True)


def find_engine() -> Path | None:
    """Locate llama-server (bundled runtime first, then env override)."""
    env = os.environ.get("AIK3_ENGINE")
    if env and Path(env).is_file():
        return Path(env)
    base = INSTALL_DIR / "runtime" / "llama"
    if IS_WINDOWS:
        names = ["llama-server.exe", "llama-server-avx.exe"]
        if not cpu_has_avx2():
            names.reverse()
    else:
        names = ["llama-server"]
    for name in names:
        cand = base / name
        if cand.is_file():
            return cand
    return None


def cpu_has_avx2() -> bool:
    """Windows: PF_AVX2_INSTRUCTIONS_AVAILABLE (40). Elsewhere assume the native build."""
    if not IS_WINDOWS:
        return True
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
    except Exception:
        return False


def find_model() -> Path | None:
    env = os.environ.get("AIK3_MODEL")
    if env and Path(env).is_file():
        return Path(env)
    for d in (INSTALL_DIR / "models", DATA_DIR / "models"):
        if d.is_dir():
            ggufs = sorted(p for p in d.glob("*.gguf") if not p.name.startswith("mmproj"))
            if ggufs:
                return ggufs[0]
    return None
