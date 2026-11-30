"""Briefing (إيجاز) builder: progress dashboards, tables and photo slides -> PowerPoint and PDF.

Slides are described once as a list of simple elements (rectangles, text, images) on a
960 x 540 pt canvas (16:9) and rendered by two back-ends, so the PowerPoint and the PDF
look the same. The PDF is produced directly (no Office needed).
"""
import json
import math
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from . import config, db

W, H = 960.0, 540.0
EMU = 12700  # EMU per point

THEMES = {
    "green": {"primary": "#2F5A2C", "dark": "#1F3D1D", "accent": "#C9A227", "soft": "#E7EFE4", "frame": "#3B6B35",
              "bar": "#16A34A", "danger": "#B91C1C", "text": "#1E2A1E", "muted": "#6B7A68"},
    "navy": {"primary": "#1F4E79", "dark": "#14345C", "accent": "#C9A227", "soft": "#E6EEF7", "frame": "#1F4E79",
             "bar": "#2E8B9A", "danger": "#B91C1C", "text": "#17212F", "muted": "#64748B"},
    "sand": {"primary": "#7A5C2E", "dark": "#5A4220", "accent": "#2F5A2C", "soft": "#F3ECDF", "frame": "#7A5C2E",
             "bar": "#B7791F", "danger": "#B91C1C", "text": "#2B2116", "muted": "#7C6F5B"},
}

ICONS = ["pin", "building", "drone", "shield", "road", "tools", "tent", "target", "flag", "chart", "check", "star"]
ICON_LABELS = {"pin": "موقع", "building": "منشأة", "drone": "طائرة مسيرة", "shield": "حماية", "road": "طريق",
               "tools": "صيانة", "tent": "تجهيزات", "target": "هدف", "flag": "راية", "chart": "مؤشر",
               "check": "إنجاز", "star": "تميّز"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS briefings(
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  data TEXT NOT NULL,
  created REAL NOT NULL,
  updated REAL NOT NULL
);
"""


# ====================================================================== storage
def _init():
    c = db.conn()
    c.executescript(SCHEMA)
    c.commit()


def _dir(bid: int) -> Path:
    p = config.DATA_DIR / "briefings" / str(bid)
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_data() -> dict:
    s = db.all_settings()
    return {
        "title": "إيجاز",
        "subtitle": "موقف سير العمل",
        "unit": s.get("org_unit") or s.get("org_name") or "",
        "date": time.strftime("%Y/%m/%d"),
        "version": "",
        "theme": "green",
        "basmala": True,
        "agenda": True,
        "dashboard": True,
        "summary": False,
        "closing": "نهاية الإيجاز",
        "photos_per_slide": 4,
        "sections": [],
    }


def new_section(name: str = "", icon: str = "pin") -> dict:
    return {"id": uuid.uuid4().hex[:8], "name": name, "icon": icon, "total": 0, "done": 0, "note": "",
            "layout": "grid", "photos": []}


def list_briefings() -> list[dict]:
    _init()
    out = []
    for r in db.conn().execute("SELECT id,title,data,updated FROM briefings ORDER BY updated DESC"):
        d = json.loads(r["data"])
        secs = d.get("sections", [])
        total = sum(int(x.get("total") or 0) for x in secs)
        done = sum(min(int(x.get("done") or 0), int(x.get("total") or 0)) for x in secs)
        out.append({"id": r["id"], "title": r["title"], "updated": r["updated"], "sections": len(secs),
                    "photos": sum(len(x.get("photos", [])) for x in secs),
                    "percent": round(100 * done / total) if total else 0, "date": d.get("date", "")})
    return out


def get_briefing(bid: int) -> dict | None:
    _init()
    r = db.conn().execute("SELECT * FROM briefings WHERE id=?", (bid,)).fetchone()
    if not r:
        return None
    d = {**default_data(), **json.loads(r["data"])}
    d["id"] = r["id"]
    return d


def save_briefing(data: dict, bid: int | None = None) -> int:
    _init()
    c = db.conn()
    data = {k: v for k, v in data.items() if k != "id"}
    title = (data.get("title") or "إيجاز").strip()[:200]
    now = time.time()
    if bid:
        c.execute("UPDATE briefings SET title=?, data=?, updated=? WHERE id=?",
                  (title, json.dumps(data, ensure_ascii=False), now, bid))
    else:
        bid = c.execute("INSERT INTO briefings(title,data,created,updated) VALUES(?,?,?,?)",
                        (title, json.dumps(data, ensure_ascii=False), now, now)).lastrowid
    c.commit()
    return bid


def delete_briefing(bid: int) -> None:
    _init()
    c = db.conn()
    c.execute("DELETE FROM briefings WHERE id=?", (bid,))
    c.commit()
    shutil.rmtree(config.DATA_DIR / "briefings" / str(bid), ignore_errors=True)


def duplicate_briefing(bid: int, keep_photos: bool = False) -> int:
    src = get_briefing(bid)
    if not src:
        raise ValueError("الإيجاز غير موجود.")
    data = json.loads(json.dumps(src))
    data.pop("id", None)
    data["date"] = time.strftime("%Y/%m/%d")
    data["title"] = src["title"]
    new_id = save_briefing(data)
    for sec in data["sections"]:
        if keep_photos:
            for ph in sec["photos"]:
                for key in ("path", "after"):
                    if ph.get(key) and Path(ph[key]).is_file():
                        dst = _dir(new_id) / Path(ph[key]).name
                        shutil.copy2(ph[key], dst)
                        ph[key] = str(dst)
        else:
            sec["photos"] = []
    save_briefing(data, new_id)
    return new_id


def store_photo(bid: int, name: str, raw: bytes) -> str:
    """Saves an uploaded photo (EXIF-rotated, max 1800 px) and returns its path."""
    import io
    with Image.open(io.BytesIO(raw)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1800, 1800), Image.LANCZOS)
        p = _dir(bid) / (uuid.uuid4().hex[:12] + ".jpg")
        im.save(p, "JPEG", quality=86, optimize=True)
    return str(p)


# ====================================================================== drawing helpers
def _rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _icon_png(kind: str, color: str, size: int = 160) -> Path:
    out = config.DATA_DIR / "briefings" / "_icons"
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"{kind}-{color.lstrip('#')}.png"
    if p.is_file():
        return p
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = _rgb(color)
    d.ellipse((0, 0, s - 1, s - 1), fill=c + (38,))
    k, w = s / 2, max(6, s // 18)
    col = c + (255,)
    if kind == "pin":
        d.ellipse((k - s * .2, s * .2, k + s * .2, s * .6), outline=col, width=w)
        d.polygon([(k - s * .17, s * .5), (k + s * .17, s * .5), (k, s * .8)], fill=col)
        d.ellipse((k - s * .07, s * .33, k + s * .07, s * .47), fill=col)
    elif kind == "building":
        d.polygon([(s * .2, s * .45), (k, s * .25), (s * .8, s * .45)], fill=col)
        d.rectangle((s * .25, s * .45, s * .75, s * .75), outline=col, width=w)
        for i in range(3):
            x = s * (.32 + i * .13)
            d.rectangle((x, s * .52, x + s * .07, s * .68), fill=col)
    elif kind == "drone":
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            cx, cy = k + dx * s * .2, k + dy * s * .2
            d.line([(k, k), (cx, cy)], fill=col, width=w)
            d.ellipse((cx - s * .1, cy - s * .1, cx + s * .1, cy + s * .1), outline=col, width=max(4, w - 2))
        d.rectangle((k - s * .07, k - s * .07, k + s * .07, k + s * .07), fill=col)
    elif kind == "shield":
        d.polygon([(k, s * .2), (s * .75, s * .3), (s * .7, s * .6), (k, s * .82), (s * .3, s * .6), (s * .25, s * .3)], outline=col, width=w)
        d.line([(s * .4, s * .5), (s * .48, s * .6), (s * .62, s * .4)], fill=col, width=w)
    elif kind == "road":
        d.polygon([(s * .4, s * .2), (s * .6, s * .2), (s * .8, s * .8), (s * .2, s * .8)], outline=col, width=w)
        for y in (.3, .48, .66):
            d.line([(k, s * y), (k, s * (y + .09))], fill=col, width=w)
    elif kind == "tools":
        d.line([(s * .28, s * .72), (s * .7, s * .3)], fill=col, width=w + 4)
        d.ellipse((s * .6, s * .2, s * .8, s * .4), outline=col, width=w)
        d.line([(s * .3, s * .3), (s * .72, s * .72)], fill=col, width=w)
    elif kind == "tent":
        d.polygon([(k, s * .22), (s * .82, s * .75), (s * .18, s * .75)], outline=col, width=w)
        d.polygon([(k, s * .45), (s * .58, s * .75), (s * .42, s * .75)], fill=col)
    elif kind == "target":
        for r in (.32, .21, .1):
            d.ellipse((k - s * r, k - s * r, k + s * r, k + s * r), outline=col, width=w)
    elif kind == "flag":
        d.line([(s * .3, s * .2), (s * .3, s * .82)], fill=col, width=w)
        d.polygon([(s * .3, s * .22), (s * .75, s * .33), (s * .3, s * .48)], fill=col)
    elif kind == "chart":
        for i, hgt in enumerate((.25, .4, .55)):
            x = s * (.27 + i * .17)
            d.rectangle((x, s * (.75 - hgt), x + s * .11, s * .75), fill=col)
    elif kind == "check":
        d.line([(s * .27, s * .52), (s * .43, s * .68), (s * .74, s * .33)], fill=col, width=w + 4, joint="curve")
    else:  # star
        pts = []
        for i in range(10):
            a = math.pi / 2 + i * math.pi / 5
            r = s * (.32 if i % 2 == 0 else .14)
            pts.append((k + r * math.cos(a), k - r * math.sin(a)))
        d.polygon(pts, fill=col)
    img.save(p)
    return p


def _photo_tile(path: str, w_pt: float, h_pt: float, frame: str, label: str = "") -> Path:
    """Cover-crop a photo to the slot, round its corners and draw the coloured frame into it."""
    scale = 1.7  # pixels per point (sharp on screen and print, small files)
    W_, H_ = max(40, int(w_pt * scale)), max(40, int(h_pt * scale))
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = ImageOps.fit(im, (W_, H_), Image.LANCZOS)
    rad = int(min(W_, H_) * 0.09)
    bw = max(5, int(min(W_, H_) * 0.022))
    mask = Image.new("L", (W_, H_), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W_ - 1, H_ - 1), radius=rad, fill=255)
    tile = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    tile.paste(im, (0, 0), mask)
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle((bw // 2, bw // 2, W_ - 1 - bw // 2, H_ - 1 - bw // 2), radius=rad, outline=_rgb(frame), width=bw)
    out = config.DATA_DIR / "briefings" / "_tiles"
    out.mkdir(parents=True, exist_ok=True)
    # flatten onto white (slides are white) and store as JPEG to keep decks small
    flat = Image.new("RGB", (W_, H_), (255, 255, 255))
    flat.paste(tile, (0, 0), tile)
    p = out / (uuid.uuid4().hex[:12] + ".jpg")
    flat.save(p, "JPEG", quality=82, optimize=True, progressive=True)
    return p


def _watermark_png(logo: Path) -> Path:
    out = config.DATA_DIR / "briefings" / "_tiles"
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"wm-{int(logo.stat().st_mtime)}.png"
    if not p.is_file():
        with Image.open(logo) as im:
            im = ImageOps.grayscale(im.convert("RGBA").convert("RGB")).convert("RGBA")
            alpha = Image.open(logo).convert("RGBA").getchannel("A").point(lambda a: int(a * 0.10))
            im.putalpha(alpha)
            im.save(p)
    return p


# ====================================================================== slide model
class Slide:
    def __init__(self):
        self.items: list[tuple] = []

    def rect(self, x, y, w, h, fill=None, line=None, lw=1.0, radius=0.0):
        self.items.append(("rect", x, y, w, h, fill, line, lw, radius))

    def text(self, x, y, w, h, text, size=18, bold=False, color="#000000", align="right", valign="middle"):
        if str(text).strip():
            self.items.append(("text", x, y, w, h, str(text), size, bold, color, align, valign))

    def image(self, x, y, w, h, path):
        if path and Path(path).is_file():
            self.items.append(("image", x, y, w, h, str(path)))


def _chrome(sl: Slide, th: dict, logos: dict, data: dict, watermark=True):
    """Common frame: faint emblem, logos in the corners, side bar, footer."""
    if watermark and logos.get("wm"):
        sl.image(-90, 90, 420, 420, logos["wm"])
    if logos.get("right"):
        sl.image(W - 92, 14, 70, 70, logos["right"])
    if logos.get("left"):
        sl.image(20, 14, 70, 70, logos["left"])
    sl.rect(W - 14, 200, 14, 120, fill=th["bar"])
    foot = " · ".join(x for x in (data.get("unit"), data.get("date"), data.get("version")) if x)
    sl.text(W / 2 - 250, H - 24, 500, 18, foot, size=9, color=th["muted"], align="center")


def _boxed_title(sl: Slide, th: dict, text: str, sub: str = ""):
    bw, bh = 560, 150 if sub else 110
    x, y = (W - bw) / 2, (H - bh) / 2
    sl.rect(x, y, bw, bh, fill="#FFFFFF", line=th["danger"] if th is THEMES["green"] else th["primary"], lw=3, radius=0.16)
    if sub:
        sl.text(x + 20, y + 14, bw - 40, 70, text, size=36, bold=True, color=th["text"], align="center")
        sl.text(x + 20, y + 84, bw - 40, 50, sub, size=22, color=th["primary"], align="center")
    else:
        sl.text(x + 20, y + 10, bw - 40, bh - 20, text, size=40, bold=True, color=th["text"], align="center")


def _caption(sl: Slide, th: dict, text: str):
    sl.rect(W - 40 - 520, 92, 520, 36, fill="#FFFFFF", line=th["frame"], lw=1.2, radius=0.12)
    sl.text(W - 40 - 510, 92, 500, 36, text, size=18, bold=True, color=th["text"], align="right")


def _pct(sec) -> tuple[int, int, int, int]:
    total = max(0, int(sec.get("total") or 0))
    done = max(0, min(int(sec.get("done") or 0), total)) if total else max(0, int(sec.get("done") or 0))
    rem = max(0, total - done)
    pct = round(100 * done / total) if total else 0
    return total, done, rem, pct


def build_slides(data: dict) -> list[Slide]:
    th = THEMES.get(data.get("theme"), THEMES["green"])
    logos = {}
    if config.ORG_LOGO.is_file():
        logos["left"] = str(config.ORG_LOGO)
        logos["wm"] = str(_watermark_png(config.ORG_LOGO))
    logo2 = config.ORG_LOGO2
    if logo2.is_file():
        logos["right"] = str(logo2)
    secs = [s for s in data.get("sections", []) if (s.get("name") or "").strip()]
    slides: list[Slide] = []

    # 1. title
    sl = Slide()
    _chrome(sl, th, logos, data)
    _boxed_title(sl, th, data.get("title") or "إيجاز", data.get("subtitle", ""))
    slides.append(sl)

    # 2. dashboard
    if data.get("dashboard", True) and secs:
        sl = Slide()
        _chrome(sl, th, logos, data, watermark=False)
        T = sum(_pct(s)[0] for s in secs)
        D = sum(_pct(s)[1] for s in secs)
        R = sum(_pct(s)[2] for s in secs)
        sl.text(W - 520, 18, 400, 22, data.get("subtitle") or "موقف سير العمل", size=12, color=th["muted"], align="right")
        sl.text(W - 520, 40, 400, 40, data.get("unit") or data.get("title") or "", size=26, bold=True, color=th["text"], align="right")
        tiles = [("الإجمالي العام", T, th["dark"], "#FFFFFF"), ("إجمالي المنجز", D, th["primary"], "#FFFFFF"),
                 ("إجمالي المتبقي", R, "#FFFFFF", th["danger"])]
        tx = 340
        for label, val, bg, fg in tiles:
            sl.rect(tx, 22, 100, 62, fill=bg, line=th["danger"] if bg == "#FFFFFF" else None, lw=1.2, radius=0.14)
            sl.text(tx, 26, 100, 16, label, size=9, color=fg if bg != "#FFFFFF" else th["danger"], align="center")
            sl.text(tx, 42, 100, 38, str(val), size=24, bold=True, color=fg, align="center")
            tx -= 112
        n = len(secs)
        cols = min(4, n) if n <= 4 else min(4, math.ceil(n / 2))
        rows = math.ceil(n / cols)
        gap = 14
        area_x, area_y, area_w, area_h = 60, 110, W - 120, H - 160
        cw = (area_w - gap * (cols - 1)) / cols
        ch = min(250, (area_h - gap * (rows - 1)) / rows)
        for i, sec in enumerate(secs):
            r, c = divmod(i, cols)
            x = area_x + area_w - (c + 1) * cw - c * gap   # right-to-left
            y = area_y + r * (ch + gap)
            total, done, rem, pct = _pct(sec)
            sl.rect(x, y, cw, ch, fill="#FFFFFF", line="#D6DDD3", lw=1, radius=0.08)
            sl.text(x + 10, y + 8, 40, 18, "%02d" % (i + 1), size=10, color=th["muted"], align="left")
            sl.image(x + cw - 50, y + 10, 38, 38, _icon_png(sec.get("icon") or "pin", th["primary"]))
            sl.text(x + 10, y + 50, cw - 20, 40, sec["name"], size=13 if len(sec["name"]) < 30 else 11, bold=True, color=th["text"], align="right")
            sl.text(x + 10, y + ch * 0.40, cw - 20, 46, f"{pct}%", size=30, bold=True, color=th["primary"], align="right")
            by = y + ch * 0.40 + 52
            sl.rect(x + 12, by, cw - 24, 7, fill="#E8E2D3", radius=0.5)
            if pct:
                sl.rect(x + 12 + (cw - 24) * (1 - pct / 100), by, (cw - 24) * pct / 100, 7, fill=th["primary"], radius=0.5)
            colw = (cw - 24) / 3
            for j, (lab, val, colr) in enumerate((("الإجمالي", total, th["text"]), ("المنجز", done, th["primary"]), ("المتبقي", rem, th["danger"]))):
                cx = x + cw - 12 - (j + 1) * colw
                sl.text(cx, by + 14, colw, 14, lab, size=8, color=th["muted"], align="center")
                sl.text(cx, by + 28, colw, 24, str(val), size=15, bold=True, color=colr, align="center")
        slides.append(sl)

    # 3. basmala
    if data.get("basmala", True):
        sl = Slide()
        _chrome(sl, th, logos, data)
        sl.text(60, 180, W - 120, 120, "بسم الله الرحمن الرحيم", size=54, bold=True, color=th["text"], align="center")
        slides.append(sl)

    # 4. agenda
    if data.get("agenda", True) and secs:
        sl = Slide()
        _chrome(sl, th, logos, data)
        sl.rect(W - 40 - 220, 96, 220, 36, fill="#FFFFFF", line=th["frame"], lw=1.2, radius=0.12)
        sl.text(W - 40 - 210, 96, 200, 36, "عناصر الإيجاز:", size=20, bold=True, color=th["text"], align="right")
        bx, by, bw = W - 40 - 560, 150, 560
        bh = min(340, 30 + 44 * len(secs))
        sl.rect(bx, by, bw, bh, fill="#FFFFFF", line=th["danger"] if th is THEMES["green"] else th["primary"], lw=2.5, radius=0.08)
        for i, sec in enumerate(secs[:7]):
            sl.text(bx + 20, by + 16 + i * 44, bw - 40, 40, f"{i + 1}. {sec['name']}", size=22, color=th["text"], align="right")
        slides.append(sl)

    # 5. optional executive summary (computed, no AI needed)
    if data.get("summary") and secs:
        sl = Slide()
        _chrome(sl, th, logos, data)
        _caption(sl, th, "الملخص التنفيذي:")
        T = sum(_pct(s)[0] for s in secs)
        D = sum(_pct(s)[1] for s in secs)
        overall = round(100 * D / T) if T else 0
        best = max(secs, key=lambda s: _pct(s)[3])
        worst = min(secs, key=lambda s: _pct(s)[3])
        lines = [f"بلغت نسبة الإنجاز الإجمالية {overall}% ({D} من أصل {T}).",
                 f"أعلى نسبة إنجاز: {best['name']} ({_pct(best)[3]}%).",
                 f"أقل نسبة إنجاز: {worst['name']} ({_pct(worst)[3]}%)، والمتبقي {_pct(worst)[2]}."]
        lines += [s["note"].strip() for s in secs if (s.get("note") or "").strip()][:3]
        for i, ln in enumerate(lines):
            sl.text(80, 160 + i * 52, W - 180, 46, "◂ " + ln, size=20, color=th["text"], align="right")
        slides.append(sl)

    # 6. per section: table + photos
    for sec in secs:
        total, done, rem, pct = _pct(sec)
        sl = Slide()
        _chrome(sl, th, logos, data)
        _caption(sl, th, f"ما تم إنجازه من {sec['name']}:")
        heads = [sec["name"], "المنجز", "المتبقي", "نسبة الإنجاز"]
        vals = [str(total), str(done), str(rem), f"{pct}%"]
        tw, tx0, ty = 720, W - 60 - 720, 160
        cw = tw / 4
        for j in range(4):
            x = tx0 + tw - (j + 1) * cw
            sl.rect(x, ty, cw, 56, fill=th["primary"], line="#FFFFFF", lw=1)
            sl.text(x + 6, ty, cw - 12, 56, heads[j], size=15, bold=True, color="#FFFFFF", align="center")
            fill = th["primary"] if j % 2 == 0 else "#D9DEE5"
            sl.rect(x, ty + 56, cw, 50, fill=fill, line="#FFFFFF", lw=1)
            sl.text(x + 6, ty + 56, cw - 12, 50, vals[j], size=20, bold=True, color="#FFFFFF" if j % 2 == 0 else th["text"], align="center")
        # progress bar under the table
        by = ty + 140
        sl.rect(tx0, by, tw, 14, fill="#E8E2D3", radius=0.5)
        if pct:
            sl.rect(tx0 + tw * (1 - pct / 100), by, tw * pct / 100, 14, fill=th["bar"], radius=0.5)
        if (sec.get("note") or "").strip():
            sl.text(tx0, by + 30, tw, 120, sec["note"].strip(), size=16, color=th["text"], align="right", valign="top")
        slides.append(sl)

        photos = [p for p in sec.get("photos", []) if p.get("path") and Path(p["path"]).is_file()]
        if sec.get("layout") == "before_after":
            for ph in photos:
                if not (ph.get("after") and Path(ph["after"]).is_file()):
                    continue
                sl = Slide()
                _chrome(sl, th, logos, data)
                _caption(sl, th, ph.get("caption") or sec["name"])
                tw_, thh = 320, 355
                for k, (lab, pth) in enumerate((("قبل", ph["path"]), ("بعد", ph["after"]))):
                    x = W - 120 - (k + 1) * tw_ - k * 60
                    sl.image(x, 135, tw_, thh, _photo_tile(pth, tw_, thh, th["frame"]))
                    sl.rect(x + tw_ - 74, 150, 56, 30, fill="#FFFFFF", line=th["frame"], lw=1, radius=0.2)
                    sl.text(x + tw_ - 74, 150, 56, 30, lab, size=15, bold=True, color=th["text"], align="center")
                slides.append(sl)
            photos = [p for p in photos if not p.get("after")]
        per = max(1, min(6, int(data.get("photos_per_slide") or 4)))
        # spread photos evenly (5 photos -> 3 + 2, not 4 + 1)
        groups = math.ceil(len(photos) / per) if photos else 0
        size = math.ceil(len(photos) / groups) if groups else per
        for k in range(0, len(photos), size):
            chunk = photos[k:k + size]
            sl = Slide()
            _chrome(sl, th, logos, data)
            if k == 0 or data.get("repeat_caption", True):
                _caption(sl, th, sec["name"])
            n = len(chunk)
            gap = 18
            top = 145
            if n <= 4:
                tw_ = min(210, (W - 120 - gap * (n - 1)) / n)
                thh = min(370, H - top - 40)
                x0 = (W - (n * tw_ + (n - 1) * gap)) / 2
                for i, ph in enumerate(chunk):
                    x = x0 + (n - 1 - i) * (tw_ + gap)  # first photo on the right
                    sl.image(x, top, tw_, thh, _photo_tile(ph["path"], tw_, thh, th["frame"]))
                    if ph.get("caption"):
                        sl.text(x, top + thh + 4, tw_, 22, ph["caption"], size=11, color=th["text"], align="center")
            else:
                cols = 3
                tw_, thh = 250, 175
                x0 = (W - (cols * tw_ + (cols - 1) * gap)) / 2
                for i, ph in enumerate(chunk):
                    r, c = divmod(i, cols)
                    x = x0 + (cols - 1 - c) * (tw_ + gap)
                    y = top + r * (thh + gap + 8)
                    sl.image(x, y, tw_, thh, _photo_tile(ph["path"], tw_, thh, th["frame"]))
            slides.append(sl)

    # 7. closing
    sl = Slide()
    _chrome(sl, th, logos, data)
    _boxed_title(sl, th, data.get("closing") or "نهاية الإيجاز")
    slides.append(sl)
    return slides


# ====================================================================== back-ends
def _font_files():
    from .imaging import _font_file
    return _font_file("regular"), _font_file("bold")


def render_pdf(slides: list[Slide], out: Path) -> Path:
    import pymupdf
    reg, bold = _font_files()
    arch, css_fonts = None, ""
    if reg:
        arch = pymupdf.Archive(os.path.dirname(reg))
        css_fonts = "@font-face{font-family:AR;src:url(%s);}" % os.path.basename(reg)
        if bold and os.path.dirname(bold) == os.path.dirname(reg):
            css_fonts += "@font-face{font-family:AR;src:url(%s);font-weight:bold;}" % os.path.basename(bold)
    doc = pymupdf.open()
    scratch = pymupdf.open()
    for sl in slides:
        page = doc.new_page(width=W, height=H)
        for it in sl.items:
            kind = it[0]
            if kind == "rect":
                _, x, y, w, h, fill, line, lw, radius = it
                r = pymupdf.Rect(x, y, x + w, y + h)
                page.draw_rect(r, color=tuple(c / 255 for c in _rgb(line)) if line else None,
                               fill=tuple(c / 255 for c in _rgb(fill)) if fill else None,
                               width=lw if line else 0, radius=min(0.5, radius) if radius else None)
            elif kind == "image":
                _, x, y, w, h, path = it
                page.insert_image(pymupdf.Rect(x, y, x + w, y + h), filename=path, keep_proportion=True)
            else:
                _, x, y, w, h, text, size, bold_, color, align, valign = it
                # RTL boxes read text-align left/right as start/end
                css_align = {"right": "left", "left": "right"}.get(align, align)
                html = ('<div dir="rtl" style="text-align:%s;font-size:%spx;color:%s;%s;line-height:1.25">%s</div>'
                        % (css_align, size, color, "font-weight:bold" if bold_ else "", _esc(text).replace("\n", "<br>")))
                css = css_fonts + "*{font-family:AR;margin:0;padding:0}"
                rect = pymupdf.Rect(x, y, x + w, y + h)
                if valign == "middle":
                    tmp = scratch.new_page(width=W, height=H)
                    spare, scale = tmp.insert_htmlbox(pymupdf.Rect(0, 0, w, h), html, css=css, archive=arch, scale_low=0.4)
                    scratch.delete_page(-1)
                    if spare > 0:
                        rect = pymupdf.Rect(x, y + spare / 2, x + w, y + h)
                page.insert_htmlbox(rect, html, css=css, archive=arch, scale_low=0.4)
    try:
        doc.subset_fonts()   # each text box embeds the font; keep only the glyphs used
    except Exception:
        pass
    doc.save(str(out), deflate=True, garbage=4)
    doc.close()
    return out


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_pptx(slides: list[Slide], out: Path) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Emu, Pt
    from .office import _pptx_rtl, _pptx_run

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(int(W * EMU)), Emu(int(H * EMU))
    blank = prs.slide_layouts[6]
    font = "Segoe UI"
    for sl in slides:
        s = prs.slides.add_slide(blank)
        for it in sl.items:
            kind = it[0]
            if kind == "rect":
                _, x, y, w, h, fill, line, lw, radius = it
                shp = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                         Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int(h * EMU)))
                if radius:
                    shp.adjustments[0] = min(0.5, radius)
                if fill:
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = RGBColor.from_string(fill.lstrip("#"))
                else:
                    shp.fill.background()
                if line:
                    shp.line.color.rgb = RGBColor.from_string(line.lstrip("#"))
                    shp.line.width = Pt(lw)
                else:
                    shp.line.fill.background()
                shp.shadow.inherit = False
            elif kind == "image":
                _, x, y, w, h, path = it
                with Image.open(path) as im:
                    iw, ih = im.size
                k = min(w / iw, h / ih)
                dw, dh = iw * k, ih * k
                s.shapes.add_picture(path, Emu(int((x + (w - dw) / 2) * EMU)), Emu(int((y + (h - dh) / 2) * EMU)),
                                     Emu(int(dw * EMU)), Emu(int(dh * EMU)))
            else:
                _, x, y, w, h, text, size, bold_, color, align, valign = it
                tb = s.shapes.add_textbox(Emu(int(x * EMU)), Emu(int(y * EMU)), Emu(int(w * EMU)), Emu(int(h * EMU)))
                tf = tb.text_frame
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                tf.vertical_anchor = {"middle": MSO_ANCHOR.MIDDLE, "top": MSO_ANCHOR.TOP, "bottom": MSO_ANCHOR.BOTTOM}[valign]
                for i, line_ in enumerate(text.split("\n")):
                    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    _pptx_rtl(p, align)
                    _pptx_run(p, line_, size, bold=bold_, color=color.lstrip("#"), font=font)
    prs.save(str(out))
    return out


def build(bid: int, formats=("pptx", "pdf")) -> dict:
    data = get_briefing(bid)
    if not data:
        raise ValueError("الإيجاز غير موجود.")
    if not [s for s in data.get("sections", []) if (s.get("name") or "").strip()]:
        raise ValueError("أضف عنصرًا واحدًا على الأقل للإيجاز.")
    slides = build_slides(data)
    config.ensure_dirs()
    safe = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", data.get("title") or "إيجاز").strip()[:60] or "إيجاز"
    stamp = time.strftime("%Y%m%d-%H%M")
    out = {"slides": len(slides)}
    if "pptx" in formats:
        out["pptx"] = render_pptx(slides, config.OUTPUT_DIR / f"{safe} {stamp}.pptx")
    if "pdf" in formats:
        out["pdf"] = render_pdf(slides, config.OUTPUT_DIR / f"{safe} {stamp}.pdf")
    shutil.rmtree(config.DATA_DIR / "briefings" / "_tiles", ignore_errors=True)
    return out
