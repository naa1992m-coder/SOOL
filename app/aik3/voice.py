"""Offline speech-to-text with whisper.cpp (Arabic dictation and transcription of recordings).

Audio arrives as WAV (the browser records/decodes and resamples to 16 kHz mono). It is fed to
whisper-cli on stdin and the text is written to a relative file in a private work folder, so
non-ASCII Windows paths never reach the program's command line.
"""
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import config, llm

_lock = threading.Lock()   # one transcription at a time (CPU bound)


def _ascii_path(p: Path) -> str:
    s = str(p)
    if s.isascii() or not config.IS_WINDOWS:
        return s
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(s, buf, 1024) and buf.value.isascii():
            return buf.value
    except Exception:
        pass
    return s


def status() -> dict:
    exe, model = config.find_whisper()
    return {"available": bool(exe and model), "engine": exe.name if exe else "", "model": model.name if model else ""}


def _clean(text: str) -> str:
    text = re.sub(r"\[(?:BLANK_AUDIO|موسيقى|Music|music|صمت)\]|\((?:موسيقى|music)\)", " ", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    out = []
    for ln in lines:   # whisper sometimes repeats the last sentence on silence
        if not out or ln != out[-1]:
            out.append(ln)
    return re.sub(r"[ \t]+", " ", "\n".join(out)).strip()


def transcribe(wav: bytes, language: str = "ar") -> dict:
    exe, model = config.find_whisper()
    if not exe or not model:
        raise RuntimeError("التعرف على الصوت غير متوفر في هذه النسخة (محرك الصوت أو نموذجه غير موجود).")
    if len(wav) < 1000:
        raise ValueError("التسجيل قصير جدًا.")
    if not (wav[:4] == b"RIFF" or wav[:3] == b"ID3" or wav[:2] in (b"\xff\xfb", b"\xff\xf3") or wav[:4] == b"fLaC"):
        raise ValueError("صيغة الصوت غير مدعومة. استخدم WAV أو MP3 أو FLAC.")
    work = config.DATA_DIR / "voice"
    work.mkdir(parents=True, exist_ok=True)
    name = "t" + uuid.uuid4().hex[:8]
    out = work / (name + ".txt")
    args = [str(exe), "-m", _ascii_path(model), "-f", "-", "-l", language or "ar", "-nt", "-np",
            "-otxt", "-of", name, "-t", str(llm._physical_threads())]
    flags = 0x08000000 if config.IS_WINDOWS else 0   # CREATE_NO_WINDOW
    t0 = time.time()
    with _lock:
        try:
            r = subprocess.run(args, input=wav, cwd=str(work), capture_output=True, timeout=3600, creationflags=flags)
            if r.returncode != 0 or not out.exists():
                err = (r.stderr or b"").decode("utf-8", "replace")[-400:]
                raise RuntimeError("تعذر التعرف على الصوت. %s" % err.strip())
            text = out.read_text("utf-8", errors="replace")
        finally:
            if out.exists():
                out.unlink()
    text = _clean(text)
    secs = max(0.0, (len(wav) - 44) / 32000) if wav[:4] == b"RIFF" else 0
    return {"text": text, "seconds": round(time.time() - t0, 1), "audio_seconds": round(secs, 1)}
