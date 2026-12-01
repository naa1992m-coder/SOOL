"""Offline image tools: designs (cards, posters, certificates), charts, and photo/scan utilities."""
import math
import os
import re
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, features

from . import config, db

SIZES = {
    "square": (1080, 1080, "مربع (منشور)"),
    "story": (1080, 1920, "قصة / جوال"),
    "landscape": (1920, 1080, "عريض (شاشة / عرض)"),
    "a4": (2480, 3508, "A4 طولي"),
    "a4l": (3508, 2480, "A4 عرضي (شهادة)"),
    "banner": (1500, 500, "بانر"),
}

_FONT_CANDIDATES = {
    "regular": ["segoeui.ttf", "arial.ttf", "tahoma.ttf", "DejaVuSans.ttf", "NotoSansArabic-Regular.ttf", "NotoNaskhArabic-Regular.ttf"],
    "bold": ["segoeuib.ttf", "arialbd.ttf", "tahomabd.ttf", "DejaVuSans-Bold.ttf", "NotoSansArabic-Bold.ttf", "NotoNaskhArabic-Bold.ttf"],
}
_FONT_DIRS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
              "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/noto", "/usr/share/fonts/opentype/noto",
              "/usr/share/fonts/truetype", "/System/Library/Fonts/Supplemental"]
_font_cache: dict = {}


def _font_file(weight: str) -> str | None:
    for name in _FONT_CANDIDATES[weight]:
        for d in _FONT_DIRS:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
    return None


def _has_raqm() -> bool:
    try:
        return bool(features.check_feature("raqm") and features.check_feature("fribidi"))
    except Exception:
        return False


RAQM = _has_raqm()


def font(size: int, bold: bool = False):
    key = (size, bold)
    if key not in _font_cache:
        f = _font_file("bold" if bold else "regular") or _font_file("regular")
        if f:
            engine = ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC
            _font_cache[key] = ImageFont.truetype(f, size, layout_engine=engine)
        else:
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


def shape(text: str) -> str:
    """Logical Arabic text -> what Pillow should draw.

    With libraqm Pillow shapes and orders the text itself; otherwise we reshape the
    letters and apply the bidi algorithm here (basic layout).
    """
    if RAQM:
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def wrap(draw, text: str, fnt, max_width: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        words = para.split()
        cur = ""
        for w in words:
            trial = (cur + " " + w).strip()
            if draw.textlength(shape(trial), font=fnt) <= max_width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def draw_text_block(draw, text, box, size, bold=False, fill="#FFFFFF", align="center", line_gap=1.35, min_size=18):
    """Draws wrapped Arabic text inside box (x0,y0,x1,y1), shrinking the font if needed. Returns bottom y."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    while True:
        fnt = font(size, bold)
        lines = wrap(draw, text, fnt, width)
        lh = int(size * line_gap)
        if lh * len(lines) <= height or size <= min_size:
            break
        size = int(size * 0.9)
    y = y0 + max(0, (height - lh * len(lines)) // 2) if align == "center" else y0
    for line in lines:
        vis = shape(line)
        w = draw.textlength(vis, font=fnt)
        x = {"center": x0 + (width - w) / 2, "right": x1 - w, "left": x0}.get(align, x0 + (width - w) / 2)
        draw.text((x, y), vis, font=fnt, fill=fill)
        y += lh
    return y


def _rgb(h: str, default=(31, 78, 121)):
    h = (h or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return default
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _luma(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _gradient(size, c1, c2):
    """Diagonal gradient from c1 (top-right) to c2 (bottom-left)."""
    w, h = size
    base = Image.new("RGB", (w, h), c1)
    top = Image.new("RGB", (w, h), c2)
    vert = Image.linear_gradient("L").resize((w, h))
    horiz = ImageOps.mirror(Image.linear_gradient("L").rotate(90).resize((w, h)))
    mask = ImageChops.add(vert.point(lambda p: p // 2), horiz.point(lambda p: p // 2))
    return Image.composite(top, base, mask)


def _out(name: str, ext: str = ".png") -> Path:
    config.ensure_dirs()
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name).strip()[:60] or "صورة"
    return config.OUTPUT_DIR / f"{safe} {time.strftime('%Y%m%d-%H%M%S')}{ext}"


def _icon(draw, kind, cx, cy, r, color):
    if kind in (None, "", "none"):
        return
    w = max(4, r // 7)
    if kind == "star":
        pts = []
        for i in range(10):
            ang = math.pi / 2 + i * math.pi / 5
            rad = r if i % 2 == 0 else r * 0.45
            pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
        draw.polygon(pts, fill=color)
    elif kind == "check":
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=w)
        draw.line([(cx - r * 0.45, cy), (cx - r * 0.1, cy + r * 0.38), (cx + r * 0.5, cy - r * 0.35)], fill=color, width=w, joint="curve")
    elif kind == "calendar":
        draw.rounded_rectangle((cx - r, cy - r * 0.8, cx + r, cy + r), radius=r // 5, outline=color, width=w)
        draw.rectangle((cx - r, cy - r * 0.8, cx + r, cy - r * 0.35), fill=color)
        for i in range(3):
            for j in range(2):
                x = cx - r * 0.6 + i * r * 0.6
                y = cy - r * 0.05 + j * r * 0.5
                draw.rectangle((x - r * 0.12, y - r * 0.12, x + r * 0.12, y + r * 0.12), fill=color)
    elif kind == "megaphone":
        draw.polygon([(cx - r, cy - r * 0.3), (cx + r * 0.6, cy - r), (cx + r * 0.6, cy + r), (cx - r, cy + r * 0.3)], fill=color)
        draw.rectangle((cx + r * 0.6, cy - r * 0.35, cx + r, cy + r * 0.35), fill=color)
    elif kind == "document":
        draw.rounded_rectangle((cx - r * 0.75, cy - r, cx + r * 0.75, cy + r), radius=r // 6, outline=color, width=w)
        for k in range(4):
            y = cy - r * 0.5 + k * r * 0.35
            draw.line([(cx - r * 0.45, y), (cx + r * 0.45, y)], fill=color, width=max(3, w // 2))
    elif kind == "heart":
        draw.ellipse((cx - r, cy - r * 0.7, cx, cy + r * 0.2), fill=color)
        draw.ellipse((cx, cy - r * 0.7, cx + r, cy + r * 0.2), fill=color)
        draw.polygon([(cx - r * 0.97, cy - r * 0.1), (cx + r * 0.97, cy - r * 0.1), (cx, cy + r)], fill=color)
    elif kind == "trophy":
        draw.pieslice((cx - r * 0.7, cy - r * 1.1, cx + r * 0.7, cy + r * 0.3), 0, 180, fill=color)
        draw.rectangle((cx - r * 0.12, cy + r * 0.2, cx + r * 0.12, cy + r * 0.7), fill=color)
        draw.rectangle((cx - r * 0.5, cy + r * 0.7, cx + r * 0.5, cy + r * 0.9), fill=color)
        draw.arc((cx - r * 1.05, cy - r * 0.85, cx - r * 0.35, cy - r * 0.1), 90, 270, fill=color, width=w)
        draw.arc((cx + r * 0.35, cy - r * 0.85, cx + r * 1.05, cy - r * 0.1), 270, 90, fill=color, width=w)


def make_design(spec: dict, size_key: str = "square", background: str = "", logo: str = "") -> Path:
    W, H, _ = SIZES.get(size_key, SIZES["square"])
    c1, c2, acc = _rgb(spec.get("color1"), (20, 52, 92)), _rgb(spec.get("color2"), (46, 139, 154)), _rgb(spec.get("accent"), (242, 183, 5))
    style = spec.get("style") or "gradient"
    if background and Path(background).is_file():
        with Image.open(background) as bg:
            img = ImageOps.fit(bg.convert("RGB"), (W, H))
        overlay = Image.new("RGB", (W, H), c1)
        img = Image.blend(img, overlay, 0.55)
    elif style == "solid":
        img = Image.new("RGB", (W, H), c1)
    elif style == "certificate":
        img = Image.new("RGB", (W, H), (252, 250, 244))
    else:
        img = _gradient((W, H), c1, c2)
    d = ImageDraw.Draw(img)
    s = min(W, H)
    pad = int(s * 0.07)
    bg_luma = _luma(c1) if style == "solid" else (_luma(c1) + _luma(c2)) / 2
    text_color = "#FFFFFF" if bg_luma < 165 else "#1E2A38"

    if style == "certificate":
        text_color = "#1E2A38"
        d.rectangle((pad // 2, pad // 2, W - pad // 2, H - pad // 2), outline=c1, width=max(6, s // 90))
        d.rectangle((pad, pad, W - pad, H - pad), outline=acc, width=max(3, s // 220))
        title_box = (pad * 2, int(H * 0.22), W - pad * 2, int(H * 0.35))
        draw_text_block(d, spec.get("title", ""), title_box, int(s * 0.11), bold=True, fill="#%02x%02x%02x" % c1)
        draw_text_block(d, spec.get("subtitle", ""), (pad * 2, int(H * 0.36), W - pad * 2, int(H * 0.50)), int(s * 0.075), bold=True, fill="#%02x%02x%02x" % acc)
        draw_text_block(d, spec.get("body", ""), (pad * 3, int(H * 0.52), W - pad * 3, int(H * 0.74)), int(s * 0.045), fill=text_color)
        draw_text_block(d, spec.get("footer", ""), (pad * 2, int(H * 0.78), W - pad * 2, int(H * 0.88)), int(s * 0.038), fill="#555555")
    elif style == "split":
        d.rectangle((0, int(H * 0.62), W, H), fill=(255, 255, 255))
        d.rectangle((0, int(H * 0.62), W, int(H * 0.62) + max(8, s // 80)), fill=acc)
        _icon(d, spec.get("icon"), W // 2, int(H * 0.16), int(s * 0.07), "#%02x%02x%02x" % acc)
        draw_text_block(d, spec.get("title", ""), (pad, int(H * 0.26), W - pad, int(H * 0.46)), int(s * 0.1), bold=True)
        draw_text_block(d, spec.get("subtitle", ""), (pad, int(H * 0.46), W - pad, int(H * 0.60)), int(s * 0.05), fill="#EEF3F8")
        draw_text_block(d, spec.get("body", ""), (pad, int(H * 0.66), W - pad, int(H * 0.90)), int(s * 0.042), fill="#1E2A38")
        draw_text_block(d, spec.get("footer", ""), (pad, int(H * 0.91), W - pad, H - pad // 3), int(s * 0.032), fill="#5A6878")
    else:
        if style == "frame":
            d.rounded_rectangle((pad // 2, pad // 2, W - pad // 2, H - pad // 2), radius=pad // 2, outline=acc, width=max(6, s // 100))
        deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(deco)
        dd.ellipse((W - int(s * 0.42), -int(s * 0.22), W + int(s * 0.18), int(s * 0.38)), fill=(255, 255, 255, 28))
        dd.ellipse((-int(s * 0.22), H - int(s * 0.34), int(s * 0.28), H + int(s * 0.16)), fill=(0, 0, 0, 30))
        img = Image.alpha_composite(img.convert("RGBA"), deco).convert("RGB")
        d = ImageDraw.Draw(img)
        _icon(d, spec.get("icon"), W // 2, int(H * 0.2), int(s * 0.08), "#%02x%02x%02x" % acc)
        draw_text_block(d, spec.get("title", ""), (pad, int(H * 0.30), W - pad, int(H * 0.52)), int(s * 0.11), bold=True, fill=text_color)
        bar_y = int(H * 0.535)
        d.rounded_rectangle((W // 2 - s // 10, bar_y, W // 2 + s // 10, bar_y + max(6, s // 110)), radius=4, fill=acc)
        draw_text_block(d, spec.get("subtitle", ""), (pad, int(H * 0.56), W - pad, int(H * 0.68)), int(s * 0.055), bold=True, fill=text_color)
        draw_text_block(d, spec.get("body", ""), (pad, int(H * 0.69), W - pad, int(H * 0.86)), int(s * 0.042), fill=text_color)
        draw_text_block(d, spec.get("footer", ""), (pad, int(H * 0.88), W - pad, H - pad // 2), int(s * 0.032), fill=text_color)
    if not logo and config.ORG_LOGO.is_file() and spec.get("use_org_logo", True):
        logo = str(config.ORG_LOGO)
    if logo and Path(logo).is_file():
        with Image.open(logo) as lg:
            lg = lg.convert("RGBA")
            target = int(s * (0.17 if style == "certificate" else 0.16))
            k = target / max(lg.size)
            lg = lg.resize((max(1, int(lg.width * k)), max(1, int(lg.height * k))), Image.LANCZOS)
            if style == "certificate":
                img.paste(lg, ((W - lg.width) // 2, int(pad * 1.2)), lg)
            else:
                img.paste(lg, (W - pad - lg.width, pad), lg)
    out = _out(spec.get("title") or "تصميم")
    img.save(out, optimize=True)
    return out


# ------------------------------------------------------------------ charts
PALETTE = ["#1F4E79", "#2E8B9A", "#F2B705", "#D9534F", "#6F42C1", "#20A464", "#FD7E14", "#5BC0DE", "#8C564B", "#E377C2"]


def make_chart(kind: str, title: str, labels: list[str], values: list[float], size=(1600, 1000)) -> Path:
    W, H = size
    img = Image.new("RGB", (W, H), "#FFFFFF")
    d = ImageDraw.Draw(img)
    draw_text_block(d, title or "رسم بياني", (60, 30, W - 60, 120), 54, bold=True, fill="#1E2A38")
    vals = [float(v) for v in values]
    labels = [str(l) for l in labels]
    if not vals:
        raise ValueError("لا توجد قيم.")
    if kind == "pie":
        total = sum(v for v in vals if v > 0) or 1
        cx, cy, r = int(W * 0.62), int(H * 0.56), int(min(W, H) * 0.33)
        start = -90.0
        for i, v in enumerate(vals):
            ext = 360 * max(v, 0) / total
            d.pieslice((cx - r, cy - r, cx + r, cy + r), start, start + ext, fill=PALETTE[i % len(PALETTE)], outline="#FFFFFF", width=4)
            mid = math.radians(start + ext / 2)
            if ext > 12:
                pct = shape(f"{100 * v / total:.0f}٪")
                f = font(30, True)
                tx, ty = cx + r * 0.65 * math.cos(mid), cy + r * 0.65 * math.sin(mid)
                d.text((tx - d.textlength(pct, font=f) / 2, ty - 18), pct, font=f, fill="#FFFFFF")
            start += ext
        ly = int(H * 0.25)
        for i, (l, v) in enumerate(zip(labels, vals)):
            d.rectangle((int(W * 0.25), ly + 6, int(W * 0.25) + 34, ly + 40), fill=PALETTE[i % len(PALETTE)])
            draw_text_block(d, f"{l}: {v:g}", (40, ly, int(W * 0.25) - 16, ly + 46), 30, fill="#1E2A38", align="right")
            ly += 60
    else:
        left, right, top, bottom = 140, W - 80, 170, H - 170
        vmax = max(max(vals), 0) or 1
        vmin = min(min(vals), 0)
        span = vmax - vmin or 1
        f = font(24)
        for k in range(6):
            y = bottom - (bottom - top) * k / 5
            d.line([(left, y), (right, y)], fill="#E5EAF0", width=2)
            val = vmin + span * k / 5
            t = f"{val:,.0f}" if span > 10 else f"{val:.1f}"
            d.text((left - 16 - d.textlength(t, font=f), y - 14), t, font=f, fill="#6B7A8C")
        n = len(vals)
        zero_y = bottom - (bottom - top) * (0 - vmin) / span
        slot = (right - left) / n
        pts = []
        # right-to-left order for Arabic readers
        for i, v in enumerate(vals):
            cx = right - slot * (i + 0.5)
            y = bottom - (bottom - top) * (v - vmin) / span
            if kind == "line":
                pts.append((cx, y))
            else:
                bw = slot * 0.6
                d.rounded_rectangle((cx - bw / 2, min(y, zero_y), cx + bw / 2, max(y, zero_y)), radius=8, fill=PALETTE[i % len(PALETTE)] if n <= 10 else PALETTE[0])
            vt = f"{v:g}"
            d.text((cx - d.textlength(vt, font=f) / 2, min(y, zero_y) - 34), vt, font=f, fill="#1E2A38")
            draw_text_block(d, labels[i] if i < len(labels) else "", (cx - slot / 2 + 4, bottom + 12, cx + slot / 2 - 4, H - 40), 26 if n <= 8 else 20, fill="#1E2A38", min_size=12)
        if kind == "line" and len(pts) > 1:
            d.line(pts, fill=PALETTE[0], width=6, joint="curve")
            for p in pts:
                d.ellipse((p[0] - 10, p[1] - 10, p[0] + 10, p[1] + 10), fill=PALETTE[1], outline="#FFFFFF", width=3)
        d.line([(left, bottom), (right, bottom)], fill="#9AA8B8", width=3)
    out = _out(title or "رسم بياني")
    img.save(out, optimize=True)
    return out


# ------------------------------------------------------------------ photo / scan utilities
def process_image(path: str, op: str, params: dict) -> Path:
    src = Path(path)
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        fmt = "PNG"
        ext = ".png"
        if op == "resize":
            w = int(params.get("width") or 0)
            h = int(params.get("height") or 0)
            if w and h:
                im = im.resize((w, h), Image.LANCZOS)
            else:
                m = int(params.get("max") or 1600)
                im.thumbnail((m, m), Image.LANCZOS)
        elif op == "compress":
            im = im.convert("RGB")
            fmt, ext = "JPEG", ".jpg"
        elif op == "convert":
            target = (params.get("format") or "png").lower()
            fmt, ext = {"jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"), "png": ("PNG", ".png"), "webp": ("WEBP", ".webp"),
                        "bmp": ("BMP", ".bmp"), "pdf": ("PDF", ".pdf")}.get(target, ("PNG", ".png"))
            if fmt in ("JPEG", "PDF", "BMP"):
                im = im.convert("RGB")
        elif op == "scan_enhance":
            g = ImageOps.grayscale(im)
            g = ImageOps.autocontrast(g, cutoff=2)
            g = g.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=3))
            if params.get("bw"):
                g = g.point(lambda p: 255 if p > int(params.get("threshold") or 170) else 0)
            im = g
        elif op == "rotate":
            im = im.rotate(-int(params.get("angle") or 90), expand=True, fillcolor="white")
        elif op == "crop_square":
            s = min(im.size)
            im = ImageOps.fit(im, (s, s))
        elif op == "grayscale":
            im = ImageOps.grayscale(im)
        elif op == "brightness":
            im = ImageEnhance.Brightness(im.convert("RGB")).enhance(float(params.get("factor") or 1.2))
            im = ImageEnhance.Contrast(im).enhance(float(params.get("contrast") or 1.1))
        elif op == "watermark":
            im = im.convert("RGBA")
            layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            text = shape(params.get("text") or db.get_setting("org_name", "") or "AIK3")
            fs = max(24, min(im.size) // 14)
            f = font(fs, True)
            tw = d.textlength(text, font=f)
            for y in range(0, im.size[1], fs * 5):
                for x in range(-int(tw), im.size[0], int(tw + fs * 3)):
                    d.text((x + (y // (fs * 5)) % 2 * fs * 2, y), text, font=f, fill=(255, 255, 255, 70))
            layer = layer.rotate(25, center=(im.size[0] / 2, im.size[1] / 2))
            im = Image.alpha_composite(im, layer).convert("RGB")
        else:
            raise ValueError("عملية غير معروفة.")
        out = _out(src.stem + "-" + op, ext)
        save_kw = {"quality": int(params.get("quality") or 80), "optimize": True} if fmt == "JPEG" else {}
        im.save(out, fmt, **save_kw)
    return out


def images_to_pdf(paths: list[str], title: str = "صور") -> Path:
    import pymupdf
    doc = pymupdf.open()
    for p in paths:
        with Image.open(p) as im:
            w, h = im.size
        page = doc.new_page(width=595, height=595 * h / w if w else 842)
        page.insert_image(page.rect, filename=p)
    out = _out(title, ".pdf")
    doc.save(str(out), deflate=True)
    doc.close()
    return out


# ------------------------------------------------------------------ optional AI image generator (stable-diffusion.cpp)
def sd_available() -> bool:
    exe, model = db.get_setting("sd_exe", ""), db.get_setting("sd_model", "")
    if not exe:
        cand = config.INSTALL_DIR / "runtime" / "sd" / ("sd.exe" if config.IS_WINDOWS else "sd")
        exe = str(cand) if cand.is_file() else ""
    return bool(exe and Path(exe).is_file() and model and Path(model).is_file())


def sd_generate(prompt: str, negative: str = "", steps: int = 20, width: int = 512, height: int = 512) -> Path:
    exe = db.get_setting("sd_exe", "") or str(config.INSTALL_DIR / "runtime" / "sd" / ("sd.exe" if config.IS_WINDOWS else "sd"))
    model = db.get_setting("sd_model", "")
    if not (Path(exe).is_file() and model and Path(model).is_file()):
        raise RuntimeError("مولّد الصور بالذكاء الاصطناعي غير مُعدّ. حدّد ملف sd.exe وملف النموذج من الإعدادات.")
    out = _out("صورة مولدة")
    args = [exe, "-m", model, "-p", prompt, "-o", str(out), "--steps", str(steps), "-W", str(width), "-H", str(height)]
    if negative:
        args += ["-n", negative]
    kw = {"creationflags": 0x08000000} if config.IS_WINDOWS else {}
    r = subprocess.run(args, capture_output=True, timeout=3600, **kw)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError("فشل توليد الصورة: " + r.stderr.decode("utf-8", "replace")[-400:])
    return out
