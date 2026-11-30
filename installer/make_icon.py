"""Generates the app icon (aik3.ico) and installer artwork."""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, features

out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
out.mkdir(parents=True, exist_ok=True)
S = 512


def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).is_file():
            engine = ImageFont.Layout.RAQM if features.check_feature("raqm") else ImageFont.Layout.BASIC
            return ImageFont.truetype(f, size, layout_engine=engine)
    return ImageFont.load_default()


img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
c1, c2 = (46, 139, 154), (31, 95, 168)
grad = Image.new("RGB", (S, S), c1)
mask = ImageChops.add(Image.linear_gradient("L").resize((S, S)).point(lambda p: p // 2),
                      Image.linear_gradient("L").rotate(90).resize((S, S)).point(lambda p: p // 2))
grad = Image.composite(Image.new("RGB", (S, S), c2), grad, mask)
shape = Image.new("L", (S, S), 0)
ImageDraw.Draw(shape).rounded_rectangle((16, 16, S - 16, S - 16), radius=110, fill=255)
img.paste(grad, (0, 0), shape)
d = ImageDraw.Draw(img)
text = "ك3"
f = font(250)
if not features.check_feature("raqm"):
    import arabic_reshaper
    from bidi.algorithm import get_display
    text = get_display(arabic_reshaper.reshape(text))
bbox = d.textbbox((0, 0), text, font=f)
d.text(((S - (bbox[2] - bbox[0])) / 2 - bbox[0], (S - (bbox[3] - bbox[1])) / 2 - bbox[1] - 6), text, font=f, fill="white")
img.save(out / "aik3.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((128, 128), Image.LANCZOS).save(out / "aik3.png")
print("icon written to", out)
