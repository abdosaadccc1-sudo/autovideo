# -*- coding: utf-8 -*-
"""قالب الغلاف الثابت لقناة «حكايات النور» (يوتيوب 1280x720 / فيسبوك 1200x630).

القالب واحد لكل فيديو، والمتغيّر: صورة الخلفية، نص العنوان، ومزاج الألوان.
الثوابت: شارة القناة فوق شمال، نص عربي كبير بحدود وظل، والذهبي لون التمييز.

الشكل الافتراضي cinema: النص نفسه هو اللي بيقف على الصورة (من غير شريط)،
بحدود سميكة وظل قوي عشان يبان على أي خلفية. وفيه بدائل: cinema_band (نفس
النص + شريط غامق)، cinema_gold (نص ذهبي بحدود بيضا)، band، goldbar، outline.

الخط والتشكيل من thumb_pro، والخط الأسود (Tajawal Black) بيتقرأ من
assets/fonts لو موجود.
"""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageEnhance, ImageFont, ImageOps

from autovideo.media import thumb_pro

SIZES = {"youtube": (1280, 720), "facebook": (1200, 630)}

GOLD = (255, 199, 44)
CREAM = (255, 248, 231)
DARK = (8, 14, 30)

# مزاج القصة -> لون التمييز. الشكل واحد، اللون بس بيتغيّر.
PALETTES = {
    "gold": (255, 199, 44),     # ذهبي: القصص العامة
    "warm": (255, 150, 60),     # دافئ: صحراء/شمس/غروب
    "night": (128, 196, 255),   # ليلي: ليل/نجوم/قمر
    "sea": (86, 224, 214),      # بحري: بحر/محيط/موج
}
_ACCENT = PALETTES["gold"]


def palette(mood):
    """لون التمييز حسب مزاج القصة (الافتراضي ذهبي)."""
    return PALETTES.get(str(mood or "gold"), PALETTES["gold"])

BADGE_TEXT = "حكايات النور"
TAG_TEXT = "قصة قرآنية"
VARIANT = "cinema"

_HERE = os.path.dirname(os.path.abspath(__file__))
_BLACK_PATHS = (
    os.path.join(_HERE, "..", "..", "assets", "fonts", "Tajawal-Black.ttf"),
    os.path.join(_HERE, "..", "..", "..", "assets", "fonts", "Tajawal-Black.ttf"),
    os.path.join(_HERE, "fonts", "Tajawal-Black.ttf"),
    "assets/fonts/Tajawal-Black.ttf",
    os.path.expanduser("~/.cache/thumb_fonts/Tajawal-Black.ttf"),
)


def _f(size):
    """أثقل خط متاح: Tajawal Black لو موجود، وإلا خط thumb_pro."""
    for p in _BLACK_PATHS:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size, layout_engine=ImageFont.Layout.RAQM)
            except Exception:
                pass
    return thumb_pro.font(size)


def _ar(text):
    return thumb_pro.ar(text)


def _kw():
    return thumb_pro._text_kwargs()


def _tw(d, text, f):
    b = d.textbbox((0, 0), _ar(text), font=f, **_kw())
    return b[2] - b[0], b[3] - b[1]


def _fit(d, lines, max_w, max_h, start, minimum=44, gap=1.06):
    s = start
    while s > minimum:
        f = _f(s)
        if max(_tw(d, ln, f)[0] for ln in lines) <= max_w and s * gap * len(lines) <= max_h:
            return f, int(s * gap)
        s -= 2
    return _f(minimum), int(minimum * gap)


def split_lines(text, max_words=5):
    """نص الغلاف -> سطرين متوازنين. أكتر من max_words بياخد أول max_words."""
    words = [w for w in str(text or "").split() if w]
    if not words:
        return ["فيديو جديد"]
    words = words[:max_words]
    if len(words) == 1:
        return words
    best = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        diff = abs(len(a) - len(b))
        if best is None or diff < best[0]:
            best = (diff, [a, b])
    return best[1]


def _prep_bg(bg_path, size):
    W, H = size
    if bg_path and os.path.exists(bg_path):
        im = ImageOps.fit(Image.open(bg_path).convert("RGB"), (W, H), Image.LANCZOS)
        im = ImageEnhance.Color(im).enhance(1.16)
        im = ImageEnhance.Contrast(im).enhance(1.10)
        im = ImageEnhance.Brightness(im).enhance(1.05)
        return im.convert("RGBA")
    base = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(base)
    for y in range(H):
        t = y / max(H - 1, 1)
        d.line([(0, y), (W, y)],
               fill=(int(26 + 90 * t), int(40 + 52 * t), int(58 + 12 * t)))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([int(W * 0.45), int(-H * 0.35), int(W * 1.15), int(H * 0.75)],
               fill=(255, 176, 60, 130))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    return Image.alpha_composite(base.convert("RGBA"), glow)


def _scrim(base, strength=200, from_bottom=0.62, top=False):
    W, H = base.size
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    hh = int(H * from_bottom)
    for i in range(hh):
        t = i / hh
        a = int(strength * ((1 - t) ** 1.9) if not top else (t ** 1.9))
        y = H - 1 - i if not top else i
        d.line([(0, y), (W, y)], fill=(4, 8, 18, a))
    base.alpha_composite(layer)


def _crescent(base, cx, cy, r, color):
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    cut = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dc = ImageDraw.Draw(cut)
    dc.ellipse([cx - r + int(r * 0.42), cy - r - int(r * 0.18),
                cx + r + int(r * 0.42), cy + r - int(r * 0.18)], fill=(0, 0, 0, 255))
    layer = Image.composite(Image.new("RGBA", base.size, (0, 0, 0, 0)), layer, cut.split()[3])
    base.alpha_composite(layer)


def _badge(base, s, text=BADGE_TEXT):
    """شارة القناة: خلفية غامقة + إطار ذهبي مزدوج + هلال + اسم القناة."""
    W, H = base.size
    x, y = int(30 * s), int(28 * s)
    f = _f(int(36 * s))
    d = ImageDraw.Draw(base)
    w, h = _tw(d, text, f)
    pad_x, pad_y, icon = int(30 * s), int(15 * s), int(38 * s)
    box_w = w + icon + pad_x * 2 + int(14 * s)
    box_h = h + pad_y * 2
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    # ظل الشارة
    dl.rounded_rectangle([x + int(4 * s), y + int(6 * s), x + box_w + int(4 * s), y + box_h + int(6 * s)],
                         box_h // 2, fill=(0, 0, 0, 140))
    layer = layer.filter(ImageFilter.GaussianBlur(int(7 * s)))
    base.alpha_composite(layer)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.rounded_rectangle([x, y, x + box_w, y + box_h], box_h // 2, fill=(6, 10, 24, 225))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    r = box_h // 2
    d.rounded_rectangle([x, y, x + box_w, y + box_h], r,
                        outline=_ACCENT + (255,), width=max(3, int(4 * s)))
    inset = max(3, int(5 * s))
    d.rounded_rectangle([x + inset, y + inset, x + box_w - inset, y + box_h - inset],
                        r - inset, outline=(255, 226, 150, 150), width=max(1, int(1.6 * s)))
    _crescent(base, x + pad_x + icon // 2, y + box_h // 2, int(16 * s), _ACCENT + (255,))
    d = ImageDraw.Draw(base)
    d.text((x + box_w - pad_x, y + box_h // 2 - int(2 * s)), _ar(text), font=f,
           fill=CREAM + (255,), anchor="rm", **_kw())


def _tag(base, s, text=TAG_TEXT, x_right=None, y=None, color=None):
    W, H = base.size
    x_right = W - int(60 * s) if x_right is None else x_right
    y = H - int(140 * s) if y is None else y
    color = _ACCENT if color is None else color
    f = _f(int(30 * s))
    d = ImageDraw.Draw(base)
    w, h = _tw(d, text, f)
    pad_x, pad_y = int(22 * s), int(10 * s)
    box_w, box_h = w + pad_x * 2, h + pad_y * 2
    x0 = x_right - box_w
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.rounded_rectangle([x0, y, x_right, y + box_h], box_h // 2, fill=color + (255,))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    d.text((x_right - pad_x, y + box_h // 2 - 1), _ar(text), font=f,
           fill=(20, 14, 2, 255), anchor="rm", **_kw())
    return box_h


def _shadow_text(base, xy, text, f, fill, stroke_w, stroke_fill,
                 shadow=(6, 12), blur=9, alpha=225, anchor="rm", outer=None):
    """نص بحدود سميكة وظل قوي.

    outer=(عرض، لون) بيرسم حد خارجي تاني، فيبقى النص بحدين: حد داخلي فاتح
    وحد خارجي غامق — ده اللي بيخلي النص يبان على أي خلفية.
    """
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    sx, sy = xy[0] + shadow[0], xy[1] + shadow[1]
    d.text((sx, sy), _ar(text), font=f, fill=(0, 0, 0, alpha), anchor=anchor,
           stroke_width=stroke_w + 3, stroke_fill=(0, 0, 0, alpha), **_kw())
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    if outer:
        ow, oc = outer
        d.text(xy, _ar(text), font=f, fill=oc, anchor=anchor,
               stroke_width=ow, stroke_fill=oc, **_kw())
    d.text(xy, _ar(text), font=f, fill=fill, anchor=anchor,
           stroke_width=stroke_w, stroke_fill=stroke_fill, **_kw())


def _big_lines(base, lines, s, fill_top, fill_last, stroke_w, stroke_fill,
               bottom_pad=None, right_pad=None, max_h=0.44, start=0.20, outer=None):
    """سطرين كبار تحت يمين، بحدود وظل."""
    W, H = base.size
    right_pad = int(64 * s) if right_pad is None else right_pad
    bottom_pad = int(40 * s) if bottom_pad is None else bottom_pad
    d = ImageDraw.Draw(base)
    f, lh = _fit(d, lines, W - int(2.1 * right_pad), int(H * max_h), int(H * start), int(48 * s))
    total = lh * len(lines)
    top = H - bottom_pad - total
    for i, ln in enumerate(lines):
        y = top + i * lh + lh // 2
        fill = fill_last if (i == len(lines) - 1 and len(lines) > 1) else fill_top
        _shadow_text(base, (W - right_pad, y), ln, f, fill + (255,), stroke_w, stroke_fill,
                     outer=outer)
    return top


def _cinema(base, lines, s, gold=False, band=False):
    W, H = base.size
    if band:
        band_h = int(H * 0.42)
        y0 = H - band_h
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        dl = ImageDraw.Draw(layer)
        for i in range(band_h):
            a = int(240 * min(1.0, (i / max(band_h * 0.30, 1)) ** 0.8))
            dl.line([(0, y0 + i), (W, y0 + i)], fill=(5, 10, 22, a))
        base.alpha_composite(layer)
        d = ImageDraw.Draw(base)
        d.line([(0, y0), (W, y0)], fill=_ACCENT + (255,), width=max(3, int(5 * s)))
        band_bottom = int(28 * s)
        band_max_h = (band_h - int(2.2 * band_bottom)) / float(H)
        _badge(base, s)
        _big_lines(base, lines, s, CREAM, _ACCENT, max(6, int(9 * s)), (6, 10, 22, 240),
                   max_h=band_max_h, bottom_pad=band_bottom)
        return
    else:
        # تعتيم خفيف تحت بس، عشان النص يقف لوحده من غير شريط
        _scrim(base, 150, 0.50)
    _badge(base, s)
    if gold:
        _big_lines(base, lines, s, _ACCENT, _ACCENT, max(5, int(7 * s)), (255, 255, 255, 240),
                   outer=(max(9, int(12 * s)), (6, 10, 22, 245)),
                   max_h=0.40, bottom_pad=int(40 * s))
    else:
        _big_lines(base, lines, s, CREAM, _ACCENT, max(6, int(9 * s)), (6, 10, 22, 240))


def _goldbar(base, lines, s):
    W, H = base.size
    d = ImageDraw.Draw(base)
    f, lh = _fit(d, lines, W - int(220 * s), int(H * 0.34), int(120 * s), int(50 * s))
    wmax = max(_tw(d, ln, f)[0] for ln in lines)
    box_w = wmax + int(100 * s)
    box_h = lh * len(lines) + int(56 * s)
    x1, y1 = W - int(56 * s), H - int(44 * s)
    x0, y0 = x1 - box_w, y1 - box_h
    glow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([x0, y0, x1, y1], int(30 * s), fill=_ACCENT + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(int(14 * s)))
    base.alpha_composite(glow)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle([x0, y0, x1, y1], int(30 * s), fill=_ACCENT + (255,))
    for i, ln in enumerate(lines):
        y = y0 + int(28 * s) + i * lh + lh // 2
        d.text((x1 - int(46 * s), y), _ar(ln), font=f, fill=(18, 12, 4, 255),
               anchor="rm", **_kw())
    _tag(base, s, y=y0 - int(56 * s), x_right=x1)


def _band(base, lines, s):
    W, H = base.size
    band_h = int(H * 0.31)
    y0 = H - band_h
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    for i in range(band_h):
        a = int(238 * min(1.0, (i / max(band_h * 0.35, 1)) ** 0.8))
        dl.line([(0, y0 + i), (W, y0 + i)], fill=(6, 12, 26, a))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    d.line([(0, y0), (W, y0)], fill=_ACCENT + (255,), width=max(4, int(6 * s)))
    f, lh = _fit(d, lines, W - int(124 * s), band_h - int(60 * s), int(110 * s), int(48 * s))
    total = lh * len(lines)
    top = y0 + (band_h - total) // 2
    for i, ln in enumerate(lines):
        y = top + i * lh + lh // 2
        fill = _ACCENT if (i == len(lines) - 1 and len(lines) > 1) else CREAM
        d.text((W - int(62 * s), y), _ar(ln), font=f, fill=fill + (255,),
               anchor="rm", **_kw())


def _outline(base, lines, s):
    W, H = base.size
    d = ImageDraw.Draw(base)
    f, lh = _fit(d, lines, W - int(124 * s), int(H * 0.31), int(112 * s), int(46 * s))
    total = lh * len(lines)
    top = H - int(42 * s) - total
    for i, ln in enumerate(lines):
        y = top + i * lh + lh // 2
        fill = _ACCENT if (i == len(lines) - 1 and len(lines) > 1) else CREAM
        sw = max(int(6 * s), int(f.size * 0.10))
        _shadow_text(base, (W - int(62 * s), y), ln, f, fill + (255,), sw, (0, 0, 0, 255))


def make_cover(bg_path, lines, out_path, variant=None, platform="youtube",
               badge_text=BADGE_TEXT, tag=TAG_TEXT, mood="gold"):
    """يبني الغلاف ويحفظه. بيرجع المسار. بيرمي لو ماقدرش يحفظ."""
    size = SIZES.get(platform, SIZES["youtube"])
    s = size[0] / 1280.0
    lines = [ln for ln in (lines or []) if str(ln).strip()] or split_lines("فيديو جديد")
    variant = variant or VARIANT
    global _ACCENT
    _ACCENT = palette(mood)
    base = _prep_bg(bg_path, size)
    if variant == "cinema":
        _cinema(base, lines, s)
    elif variant == "cinema_band":
        _cinema(base, lines, s, band=True)
    elif variant == "cinema_gold":
        _cinema(base, lines, s, gold=True)
    elif variant == "band":
        _scrim(base, 120, 0.45)
        _badge(base, s, badge_text)
        _band(base, lines, s)
    elif variant == "outline":
        _scrim(base, 215, 0.66)
        _badge(base, s, badge_text)
        _outline(base, lines, s)
    else:
        _scrim(base, 120, 0.45)
        _badge(base, s, badge_text)
        _goldbar(base, lines, s)
    out = base.convert("RGB")
    out.save(out_path, quality=92, optimize=True, subsampling=1)
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError("cover produced no file")
    return out_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 4:
        print("usage: python -m autovideo.media.cover bg.jpg 'سطر١|سطر٢' out.jpg [variant]")
        raise SystemExit(1)
    print(make_cover(sys.argv[1], sys.argv[2].split("|"), sys.argv[3],
                     sys.argv[4] if len(sys.argv) > 4 else None))
