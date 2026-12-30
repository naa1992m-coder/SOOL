"""Text from images and scanned PDFs, fully offline.

Two engines:
  * tesseract — bundled with the app (runtime/tesseract) with Arabic + English data; works on
    every Windows machine without installing anything.
  * windows  — the OCR built into Windows 10/11 (needs the Arabic OCR language pack).
"auto" uses the bundled engine and falls back to Windows OCR. Images are cleaned up first
(orientation, greyscale, contrast, enlargement of small scans), which helps both engines.
"""
import io
import os
import re
import shutil
import subprocess
import threading
import unicodedata
from pathlib import Path

from . import config, winsys

ENGINES = {"auto": "تلقائي (الأفضل المتاح)", "tesseract": "المحرك المرفق (Tesseract)", "windows": "محرك ويندوز"}
_lock = threading.Lock()
_CACHE: dict = {}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".gif"}


def _short(p: Path) -> str:
    """Windows passes argv in the ANSI code page: give tesseract an 8.3 path when the real one is not ASCII."""
    s = str(p)
    if config.IS_WINDOWS and not s.isascii():
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(s, buf, 1024):
                return buf.value
        except Exception:
            pass
    return s


def find_tesseract() -> tuple[Path | None, Path | None]:
    """(tesseract executable, tessdata folder or None for the engine's default)."""
    env = os.environ.get("AIK3_TESSERACT")
    if env and Path(env).is_file():
        exe = Path(env)
    else:
        exe = config.INSTALL_DIR / "runtime" / "tesseract" / ("tesseract.exe" if config.IS_WINDOWS else "tesseract")
        if not exe.is_file():
            w = shutil.which("tesseract")
            exe = Path(w) if w else None
    if not exe:
        return None, None
    data = os.environ.get("AIK3_TESSDATA")
    data = Path(data) if data else exe.parent / "tessdata"
    return exe, (data if data.is_dir() else None)


def _languages(exe: Path, data: Path | None) -> list[str]:
    cmd = [str(exe), "--list-langs"] + (["--tessdata-dir", _short(data)] if data else [])
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=20, **_no_window())
        out = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
        return [ln.strip() for ln in out.splitlines()[1:] if re.fullmatch(r"[A-Za-z_]+", ln.strip())]
    except Exception:
        return []


def _no_window() -> dict:
    return {"creationflags": 0x08000000} if config.IS_WINDOWS else {}


def status() -> dict:
    exe, data = find_tesseract()
    langs = _languages(exe, data) if exe else []
    if "win" not in _CACHE:            # asking Windows takes a few seconds: once per run
        try:
            _CACHE["win"] = winsys.ocr_languages() if config.IS_WINDOWS else []
        except Exception:
            _CACHE["win"] = []
    win = _CACHE["win"]
    win_ar = any(str(x).lower().startswith("ar") for x in (win or []))
    return {"engines": ENGINES, "tesseract": bool(exe) and "ara" in langs, "tesseract_langs": langs,
            "windows": bool(win), "windows_arabic": win_ar}


# ------------------------------------------------------------------ image clean-up
def prepare(img, binarize: bool = False, denoise: bool = False):
    """Pillow image -> cleaned greyscale image ready for OCR.

    Measured on Arabic test scans: enlarging small images to ~1800 px is the biggest win;
    a median filter rescues speckled/noisy scans but blurs clean small text, so it is a
    second pass chosen by the engine's confidence (see ocr_image)."""
    from PIL import Image, ImageFilter, ImageOps
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba)
    g = img.convert("L")
    if denoise:
        g = g.filter(ImageFilter.MedianFilter(3))
    w, h = g.size
    longest = max(w, h)
    if longest < 1800:
        f = min(4.0, 1800 / max(1, longest))
        g = g.resize((int(w * f), int(h * f)), resample=Image.LANCZOS)
    elif longest > 7000:
        f = 7000 / longest
        g = g.resize((int(w * f), int(h * f)), resample=Image.LANCZOS)
    g = ImageOps.autocontrast(g, cutoff=(0, 1))   # never clip the dark end: on a sparse page it lands in the paper
    if binarize:
        hist = g.histogram()
        total = sum(hist)
        sum_all = sum(i * hist[i] for i in range(256))
        wb = sb = 0
        best, thr = 0.0, 128
        for t in range(256):               # Otsu threshold
            wb += hist[t]
            if not wb or wb == total:
                continue
            sb += t * hist[t]
            mb, mf = sb / wb, (sum_all - sb) / (total - wb)
            between = wb * (total - wb) * (mb - mf) ** 2
            if between > best:
                best, thr = between, t
        g = g.point(lambda v: 255 if v > thr else 0)
    return g


def _png(img) -> bytes:
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


# ------------------------------------------------------------------ engines
def _tesseract(png: bytes, langs: str = "ara+eng", psm: int = 3) -> tuple[str, float]:
    """-> (text, mean word confidence 0-100)."""
    exe, data = find_tesseract()
    if not exe:
        raise RuntimeError("محرك التعرف على النص المرفق غير موجود في هذه النسخة.")
    config.SCANS_DIR.mkdir(parents=True, exist_ok=True)
    base = config.SCANS_DIR / ("tess-%d" % threading.get_ident())
    cmd = [str(exe), "stdin", _short(config.SCANS_DIR) + os.sep + base.name, "-l", langs, "--psm", str(psm), "--oem", "1",
           # the row noise filter throws away short Arabic lines rich in dots (ت ث ق ف ن...) as specks
           "-c", "textord_noise_rejrows=0"]
    if data:
        cmd += ["--tessdata-dir", _short(data)]
    cmd += ["txt", "tsv"]
    env = dict(os.environ, OMP_THREAD_LIMIT="2")
    txt, tsv = base.with_suffix(".txt"), base.with_suffix(".tsv")
    try:
        with _lock:
            r = subprocess.run(cmd, input=png, capture_output=True, timeout=300, env=env, **_no_window())
        if not txt.is_file():
            raise RuntimeError("تعذر التعرف على النص: " + (r.stderr or b"").decode("utf-8", "replace")[:300])
        text = txt.read_text("utf-8", "replace")
        confs = []
        if tsv.is_file():
            for ln in tsv.read_text("utf-8", "replace").splitlines()[1:]:
                cols = ln.split("\t")
                if len(cols) >= 12 and cols[11].strip():
                    try:
                        c = float(cols[10])
                    except ValueError:
                        continue
                    if c >= 0:
                        confs.append(c)
        return text, (sum(confs) / len(confs) if confs else 0.0)
    finally:
        txt.unlink(missing_ok=True)
        tsv.unlink(missing_ok=True)


def clean_text(t: str) -> str:
    t = unicodedata.normalize("NFKC", t or "")            # Arabic presentation forms -> letters
    t = t.replace("\u0640", "")                              # tatweel
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        if not ln:
            if lines and lines[-1]:
                lines.append("")
            continue
        letters = sum(ch.isalnum() for ch in ln)
        if letters == 0 or (len(ln) > 3 and letters / len(ln) < 0.3):   # noise lines ("|| ~ ..")
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def _arabic_score(t: str) -> int:
    return sum(1 for ch in t if "\u0600" <= ch <= "\u06ff" or ch.isdigit()) + sum(1 for ch in t if ch.isascii() and ch.isalpha()) // 2


def ocr_image(img, engine: str = "auto", langs: str = "ara+eng", binarize: bool = False) -> tuple[str, str]:
    """One Pillow image -> (text, engine used)."""
    prepped = prepare(img, binarize)
    errors = []
    order = {"tesseract": ["tesseract"], "windows": ["windows"]}.get(engine, ["tesseract", "windows"])
    for eng in order:
        try:
            if eng == "tesseract":
                raw, conf = _tesseract(_png(prepped), langs)
                if conf < 88:
                    # unsure: the page-layout pass can drop whole lines of small print, and speckles hurt it,
                    # so also read it as one uniform block, and denoised; keep the result with the most
                    # confidently read words
                    def score(t, c):
                        return c * len(t.split())
                    best = score(raw, conf)
                    for args in ((prepped, 6), (prepare(img, binarize, denoise=True), 3)):
                        raw2, conf2 = _tesseract(_png(args[0]), langs, args[1])
                        if score(raw2, conf2) > best and conf2 >= conf - 12:
                            raw, conf, best = raw2, conf2, score(raw2, conf2)
                text = clean_text(raw)
            else:
                if not config.IS_WINDOWS:
                    raise RuntimeError("محرك ويندوز متاح على ويندوز فقط.")
                tmp = config.SCANS_DIR / ("ocr-%d.png" % threading.get_ident())
                config.SCANS_DIR.mkdir(parents=True, exist_ok=True)
                prepped.save(tmp)
                try:
                    text, _ = winsys.ocr_images([str(tmp)])
                finally:
                    tmp.unlink(missing_ok=True)
                text = clean_text(text)
            if text or engine != "auto":
                return text, eng
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            errors.append(str(e))
    if errors:
        raise RuntimeError(" | ".join(errors))
    return "", order[-1]


def ocr_file(path, engine: str = "auto", langs: str = "ara+eng", binarize: bool = False, max_pages: int = 200,
             progress=None) -> dict:
    """Image or PDF -> {"text", "pages", "engine"}. PDF pages that already contain text keep it."""
    from PIL import Image
    p = Path(path)
    ext = p.suffix.lower()
    pages, used = [], ""
    if ext == ".pdf":
        import pymupdf
        from .textnorm import fix_visual_arabic
        with pymupdf.open(str(p)) as doc:
            n = min(doc.page_count, max_pages)
            for i in range(n):
                page = doc[i]
                t = fix_visual_arabic(page.get_text("text", sort=True)).strip()
                if len(t) < 20:
                    pix = page.get_pixmap(dpi=300)
                    img = Image.frombytes("RGB" if pix.n < 4 else "RGBA", (pix.width, pix.height), pix.samples)
                    t, used = ocr_image(img, engine, langs, binarize)
                pages.append(t)
                if progress:
                    progress(i + 1, n)
    elif ext in IMAGE_EXT:
        with Image.open(p) as im:
            frames = getattr(im, "n_frames", 1)
            for i in range(min(frames, max_pages)):
                im.seek(i)
                t, used = ocr_image(im.copy(), engine, langs, binarize)
                pages.append(t)
                if progress:
                    progress(i + 1, frames)
    else:
        raise ValueError("صيغة غير مدعومة: اختر صورة أو ملف PDF.")
    text = ("\n\n".join(f"— صفحة {i + 1} —\n{t}" for i, t in enumerate(pages) if t) if len(pages) > 1
            else (pages[0] if pages else ""))
    return {"text": text, "pages": len(pages), "engine": used, "engine_label": ENGINES.get(used, used)}


def ocr_images(paths: list[str], engine: str = "auto") -> tuple[str, str]:
    """Drop-in replacement for winsys.ocr_images used by importing and scanning."""
    from PIL import Image
    texts, used = [], ""
    for p in paths:
        with Image.open(p) as im:
            t, used = ocr_image(im.copy(), engine)
        texts.append(t)
    return "\n\n— صفحة —\n\n".join(t for t in texts if t), used
