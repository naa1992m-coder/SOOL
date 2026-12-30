"""Transfer kit: the whole program plus an encrypted copy of the data, in ONE zip file.

On the new computer: unzip anywhere (USB stick, D:\\, Desktop) and run «AIK3.exe» — no
installation. The kit is portable (portable.txt), so everything stays in that folder. On first
start the app finds Data/incoming.aik3backup, asks for the kit password and restores the data.
"""
import os
import threading
import time
import zipfile
from pathlib import Path

from . import backup, config

INCOMING = "incoming.aik3backup"
SKIP_TOP = {"data", "output", "uninstall.exe", "uninstall aik3.exe", "portable.txt"}
JOB = {"running": False, "done": 0, "total": 0, "stage": "", "error": "", "result": None, "started": 0.0}
_lock = threading.Lock()


def program_available() -> bool:
    """True when running from an installed/portable copy (the runtime and engine are next to the app)."""
    return (config.INSTALL_DIR / "runtime").is_dir() and (config.INSTALL_DIR / "app").is_dir()


def _program_files():
    root = config.INSTALL_DIR
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if rel == Path("."):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_TOP]
            filenames = [f for f in filenames if f.lower() not in SKIP_TOP]
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for f in filenames:
            p = Path(dirpath) / f
            yield p, (rel / f).as_posix()


README = """ك3 — حزمة نقل
================
1) فك ضغط هذا الملف في أي مكان على الجهاز الجديد (مثل D:\\ أو ذاكرة USB).
2) شغّل «AIK3.exe» من المجلد الناتج — لا يحتاج تثبيتًا ولا صلاحيات مسؤول.
3) عند أول تشغيل سيطلب كلمة مرور الحزمة لاستعادة بياناتك (المكتبة والخطابات والنماذج والمستخدمين).

تنبيه: التطبيق لا يعمل إذا كان الجهاز متصلًا بأي شبكة. البيانات داخل الحزمة مشفرة (AES-256).
"""


def _build(password: str, include_program: bool):
    try:
        stamp = time.strftime("%Y-%m-%d %H%M")
        JOB.update(stage="تجهيز نسخة البيانات المشفرة…")
        bk = backup.create(password, include_models=False)
        if not include_program:
            out = config.OUTPUT_DIR / f"حزمة نقل بيانات ك3 {stamp}.aik3backup"
            bk.replace(out)
            JOB.update(result={"path": str(out), "name": out.name, "program": False, "size": out.stat().st_size})
            return
        files = list(_program_files())
        JOB.update(total=len(files) + 1, done=0, stage="نسخ البرنامج إلى الحزمة…")
        out = config.OUTPUT_DIR / f"حزمة نقل ك3 {stamp}.zip"
        tmp = out.with_suffix(".part")
        top = "AIK3"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            z.writestr(f"{top}/portable.txt", "portable\n")
            z.writestr(f"{top}/اقرأني - طريقة النقل.txt", README.encode("utf-8"))
            for p, rel in files:
                try:
                    z.write(p, f"{top}/{rel}")
                except OSError:
                    pass                      # a file in use (logs): skip it
                JOB["done"] += 1
            z.write(bk, f"{top}/Data/{INCOMING}")
            JOB["done"] += 1
        bk.unlink(missing_ok=True)
        tmp.replace(out)
        JOB.update(result={"path": str(out), "name": out.name, "program": True, "size": out.stat().st_size})
    except Exception as e:     # reported to the UI
        JOB["error"] = str(e) or e.__class__.__name__
    finally:
        JOB["running"] = False
        JOB["stage"] = ""


def start(password: str, include_program: bool = True) -> dict:
    if len(password or "") < 8:
        raise ValueError("كلمة مرور الحزمة يجب أن تكون 8 أحرف على الأقل.")
    with _lock:
        if JOB["running"]:
            raise ValueError("يجري إنشاء حزمة الآن.")
        include_program = include_program and program_available()
        JOB.update(running=True, done=0, total=0, error="", result=None, started=time.time(),
                   stage="بدء…", program=include_program)
    threading.Thread(target=_build, args=(password, include_program), daemon=True).start()
    return status()


def status() -> dict:
    s = dict(JOB)
    s["program_available"] = program_available()
    s["incoming"] = incoming()
    return s


def incoming() -> bool:
    return (config.DATA_DIR / INCOMING).is_file()


def import_incoming(password: str) -> dict:
    """Checks the kit's data with the password and stages it for restore at the next start."""
    p = config.DATA_DIR / INCOMING
    if not p.is_file():
        raise ValueError("لا توجد بيانات منقولة بانتظار الاستعادة.")
    manifest = backup.stage(p.read_bytes(), password)
    p.unlink()
    return manifest


def discard_incoming() -> None:
    (config.DATA_DIR / INCOMING).unlink(missing_ok=True)
