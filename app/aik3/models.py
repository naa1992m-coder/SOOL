"""Model manager: find, validate, recommend and benchmark local GGUF models."""
import os
import struct
import time
from pathlib import Path

from . import config, db, llm

RECOMMENDED = [
    {"name": "Qwen3.5-2B (المرفق)", "file": "Qwen3.5-2B-Q4_K_M.gguf", "size_gb": 1.3, "min_ram": 6,
     "note": "سريع على أي جهاز، جودة متوسطة في الصياغة.",
     "url": "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf"},
    {"name": "Qwen3.5-4B", "file": "Qwen3.5-4B-Q4_K_M.gguf", "size_gb": 2.7, "min_ram": 8,
     "note": "موصى به لأجهزة Core i5/i7 بذاكرة 8–16 جيجابايت: صياغة أدق وأخطاء أقل.",
     "url": "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf"},
    {"name": "Qwen3.5-9B", "file": "Qwen3.5-9B-Q4_K_M.gguf", "size_gb": 5.7, "min_ram": 16,
     "note": "أعلى جودة؛ لأجهزة Core i7 بذاكرة 16 جيجابايت أو أكثر، وأبطأ.",
     "url": "https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf"},
]


def ram_gb() -> float:
    try:
        if config.IS_WINDOWS:
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.ullTotalPhys / 2**30, 1)
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return round(int(line.split()[1]) / 2**20, 1)
    except Exception:
        pass
    return 0.0


def cpu_name() -> str:
    try:
        if config.IS_WINDOWS:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def is_gguf(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        return head[:4] == b"GGUF" and struct.unpack("<I", head[4:8])[0] in (2, 3)
    except OSError:
        return False


def search_dirs() -> list[Path]:
    home = Path.home()
    dirs = [config.INSTALL_DIR / "models", config.DATA_DIR / "models", home / "Downloads", home / "Documents",
            home / "Desktop", home / "Models"]
    if config.IS_WINDOWS:
        for drive in ("C:\\", "D:\\", "E:\\"):
            dirs.append(Path(drive) / "Models")
    return [d for d in dirs if d.is_dir()]


def find_models() -> list[dict]:
    seen, out = set(), []
    for d in search_dirs():
        try:
            files = list(d.glob("*.gguf")) + list(d.glob("*/*.gguf"))
        except OSError:
            continue
        for p in files:
            rp = str(p.resolve())
            if rp in seen or p.name.lower().startswith("mmproj"):
                continue
            seen.add(rp)
            try:
                size = p.stat().st_size
            except OSError:
                continue
            out.append({"path": str(p), "name": p.name, "size_gb": round(size / 1e9, 2), "valid": is_gguf(p),
                        "bundled": config.INSTALL_DIR in p.parents})
    return sorted(out, key=lambda x: (not x["bundled"], x["size_gb"]))


def _with_current(found: list[dict], current: Path | None) -> list[dict]:
    if current and current.is_file() and not any(Path(f["path"]).resolve() == current.resolve() for f in found):
        found.insert(0, {"path": str(current), "name": current.name, "size_gb": round(current.stat().st_size / 1e9, 2),
                         "valid": is_gguf(current), "bundled": config.INSTALL_DIR in current.parents})
    return found


def info() -> dict:
    current = llm.model_path()
    ram = ram_gb()
    rec = []
    for r in RECOMMENDED:
        rec.append({**r, "fits": (ram == 0 or ram >= r["min_ram"])})
    best = None
    for r in rec:
        if r["fits"]:
            best = r["name"]
    return {"current": str(current) if current else "", "custom": db.get_setting("model_path", ""),
            "found": _with_current(find_models(), current), "ram_gb": ram, "cpu": cpu_name(), "cores": os.cpu_count() or 0,
            "recommended": rec, "best": best, "engine": llm.status()}


def select(path: str) -> dict:
    path = (path or "").strip().strip('"')
    if path:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError("الملف غير موجود: %s" % path)
        if not is_gguf(p):
            raise ValueError("الملف ليس نموذجًا بصيغة GGUF صالحة.")
        need = p.stat().st_size / 2**30 + 1.5
        ram = ram_gb()
        if ram and need > ram:
            raise ValueError("ذاكرة الجهاز (%.0f جيجابايت) لا تكفي لهذا النموذج (يحتاج نحو %.0f)." % (ram, need))
    db.set_setting("model_path", path)
    return llm.restart()


def benchmark() -> dict:
    """Short generation to measure speed (tokens per second) on this computer."""
    import http.client
    import json
    st = llm.start(wait=True)
    if st["status"] != "ready":
        raise RuntimeError(st.get("error") or "النموذج غير جاهز.")
    t0 = time.time()
    c = http.client.HTTPConnection("127.0.0.1", llm._state["port"], timeout=300)
    payload = {"messages": [{"role": "user", "content": "اكتب فقرة من ثلاث جمل عن أهمية الانضباط في العمل."}],
               "max_tokens": 120, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}}
    c.request("POST", "/v1/chat/completions", json.dumps(payload), {"Content-Type": "application/json"})
    data = json.loads(c.getresponse().read())
    tm = data.get("timings", {}) or {}
    tps = tm.get("predicted_per_second") or 0
    words = len((data["choices"][0]["message"].get("content") or "").split())
    return {"tokens_per_sec": round(tps, 1), "prompt_ms": round(tm.get("prompt_ms", 0)), "seconds": round(time.time() - t0, 1),
            "words": words, "model": st.get("model"),
            "verdict": "سريع" if tps >= 12 else "مقبول" if tps >= 5 else "بطيء — جرّب نموذجًا أصغر"}
