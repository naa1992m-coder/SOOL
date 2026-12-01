"""Draws the ك3 app logo and writes aik3.ico (installer / shortcuts) and logo.png (UI)."""
import math
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, features

out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
out.mkdir(parents=True, exist_ok=True)
S = 1024  # draw large, downscale for crisp edges

NAVY, TEAL, GOLD = (13, 38, 72), (31, 122, 140), (226, 178, 60)


def font(size):
    for f in ("/usr/share/fonts/truetype/noto/NotoKufiArabic-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).is_file():
            engine = ImageFont.Layout.RAQM if features.check_feature("raqm") else ImageFont.Layout.BASIC
            return ImageFont.truetype(f, size, layout_engine=engine)
    return ImageFont.load_default()


def shaped(text):
    if features.check_feature("raqm"):
        return text
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def gradient(size, c1, c2):
    w, h = size
    v = Image.linear_gradient("L").resize((w, h))
    hz = Image.linear_gradient("L").rotate(90).resize((w, h))
    mask = ImageChops.add(v.point(lambda p: p // 2), hz.point(lambda p: p // 2))
    return Image.composite(Image.new("RGB", size, c2), Image.new("RGB", size, c1), mask)


def sparkle(draw, cx, cy, r, color):
    pts = []
    for i in range(8):
        ang = math.pi / 2 + i * math.pi / 4
        rad = r if i % 2 == 0 else r * 0.28
        pts.append((cx + rad * math.cos(ang), cy - rad * math.sin(ang)))
    draw.polygon(pts, fill=color)


def logo() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # soft shadow
    shadow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((70, 90, S - 70, S - 50), radius=230, fill=120)
    img.putalpha(0)
    img = Image.composite(Image.new("RGBA", (S, S), (0, 0, 0, 90)), img, shadow.filter(ImageFilter.GaussianBlur(28)))
    # body
    body = Image.new("L", (S, S), 0)
    ImageDraw.Draw(body).rounded_rectangle((60, 60, S - 60, S - 60), radius=220, fill=255)
    img.paste(gradient((S, S), NAVY, TEAL), (0, 0), body)
    d = ImageDraw.Draw(img)
    # gold ring + inner glow
    d.ellipse((170, 170, S - 170, S - 170), outline=GOLD, width=22)
    d.arc((210, 210, S - 210, S - 210), 200, 340, fill=(255, 255, 255, 60), width=10)
    # letters
    text = shaped("ك3")
    f = font(330)
    bbox = d.textbbox((0, 0), text, font=f)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((S - tw) / 2 - bbox[0], (S - th) / 2 - bbox[1] - 10), text, font=f, fill=(255, 255, 255))
    # AI sparkle
    sparkle(d, 760, 255, 95, GOLD)
    sparkle(d, 835, 375, 38, (255, 240, 200))
    return img


img = logo()
img.resize((512, 512), Image.LANCZOS).save(out / "logo.png", optimize=True)
img.resize((256, 256), Image.LANCZOS).save(out / "aik3.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((128, 128), Image.LANCZOS).save(out / "aik3.png")
print("logo written to", out)
