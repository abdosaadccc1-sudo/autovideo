# -*- coding: utf-8 -*-
"""قالب الغلاف الثابت لقناة «حكايات النور» (يوتيوب 1280x720 / فيسبوك 1200x630).

القالب واحد لكل فيديو، والمتغيّر بس: صورة الخلفية، نص العنوان، والألوان
حسب مزاج القصة. الثوابت: شارة القناة فوق شمال، وسم «قصة قرآنية»، الشريط
التحتاني، الخط (Tajawal)، ومكان النص.

الشكل الافتراضي band: شريط غامق تحت بخط ذهبي فاصل (اختيار المستخدم
٢٧ ديسمبر ٢٠٢٦: «دي حلوة جدا»). وبديلين: goldbar و outline.

الصورة بتيجي من أي مصدر: صورة مشهد سينمائية من الفيديو، أو مشهد من محرك
القصص (flat vector)، أو صورة مولّدة. القالب مابيفترضش حاجة عن مصدرها.

الاستخدام:
    from autovideo.media.cover import make_cover
    make_cover("scene.jpg", ["فتية الكهف", "٣٠٩ سنين"], "thumb.jpg", mood="night")
"""
import os

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from autovideo.media import thumb_pro

SIZES = {"youtube": (1280, 720), "facebook": (1200, 630)}

CREAM = (255, 248, 231)
DARK = (8, 14, 30)

# اللون بيتغيّر مع مزاج القصة؛ الشكل والخط والمكان مايتغيّروش.
PALETTES = {
    "gold": {"accent": (255, 199, 44), "band": (6, 12, 26),
             "title": CREAM, "second": (255, 199, 44)},
    "warm": {"accent": (255, 158, 66), "band": (26, 12, 6),
             "title": (255, 246, 232), "second": (255, 172, 92)},
    "night": {"accent": (126, 178, 255), "band": (6, 12, 34),
              "title": (238, 244, 255), "second": (150, 196, 255)},
    "sea": {"accent": (86, 222, 214), "band": (4, 20, 28),
            "title": (238, 252, 252), "second": (112, 236, 226)},
}

BADGE_TEXT = "حكايات النور"
TAG_TEXT = "قصة قرآنية"
VARIANT = "band"


def palette(mood=None):
    return PALETTES.get(str(mood or "gold"), PALETTES["gold"])


def _f(size):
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


def split_lines(text, max_words=4):
    """نص الغلاف -> سطرين متوازنين. أكتر من max_words بياخد الأول."""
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
        im = ImageEnhance.Color(im).enhance(1.14)
        im = ImageEnhance.Contrast(im).enhance(1.08)
        im = ImageEnhance.Brightness(im).enhance(1.04)
        return im.convert("RGBA")
    # مفيش صورة: تدرّج دافئ بدل ما الغلاف يفشل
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


def _badge(base, s, accent, text=BADGE_TEXT):
    W, H = base.size
    x, y = int(34 * s), int(34 * s)
    f = _f(int(34 * s))
    d = ImageDraw.Draw(base)
    w, h = _tw(d, text, f)
    pad_x, pad_y, icon = int(26 * s), int(14 * s), int(34 * s)
    box_w = w + icon + pad_x * 2 + int(12 * s)
    box_h = h + pad_y * 2
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.rounded_rectangle([x, y, x + box_w, y + box_h], box_h // 2,
                         fill=DARK + (185,), outline=accent + (255,), width=max(2, int(3 * s)))
    base.alpha_composite(layer)
    _crescent(base, x + pad_x + icon // 2, y + box_h // 2, int(15 * s), accent + (255,))
    d = ImageDraw.Draw(base)
    d.text((x + box_w - pad_x, y + box_h // 2 - int(2 * s)), _ar(text), font=f,
           fill=CREAM + (255,), anchor="rm", **_kw())


def _tag(base, s, accent, text=TAG_TEXT, x_right=None, y=None):
    W, H = base.size
    x_right = W - int(60 * s) if x_right is None else x_right
    y = H - int(140 * s) if y is None else y
    f = _f(int(30 * s))
    d = ImageDraw.Draw(base)
    w, h = _tw(d, text, f)
    pad_x, pad_y = int(22 * s), int(10 * s)
    box_w, box_h = w + pad_x * 2, h + pad_y * 2
    x0 = x_right - box_w
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    dl.rounded_rectangle([x0, y, x_right, y + box_h], box_h // 2, fill=accent + (255,))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    d.text((x_right - pad_x, y + box_h // 2 - 1), _ar(text), font=f,
           fill=(20, 14, 2, 255), anchor="rm", **_kw())
    return box_h


def _goldbar(base, lines, s, pal):
    W, H = base.size
    accent = pal["accent"]
    d = ImageDraw.Draw(base)
    f, lh = _fit(d, lines, W - int(220 * s), int(H * 0.34), int(120 * s), int(50 * s))
    wmax = max(_tw(d, ln, f)[0] for ln in lines)
    box_w = wmax + int(100 * s)
    box_h = lh * len(lines) + int(56 * s)
    x1, y1 = W - int(56 * s), H - int(44 * s)
    x0, y0 = x1 - box_w, y1 - box_h
    glow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([x0, y0, x1, y1], int(30 * s), fill=accent + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(int(14 * s)))
    base.alpha_composite(glow)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle([x0, y0, x1, y1], int(30 * s), fill=accent + (255,))
    d.rounded_rectangle([x0 + int(8 * s), y0 + int(8 * s), x1 - int(8 * s), y0 + box_h // 2],
                        int(24 * s), fill=(255, 255, 255, 60))
    for i, ln in enumerate(lines):
        y = y0 + int(28 * s) + i * lh + lh // 2
        d.text((x1 - int(46 * s), y), _ar(ln), font=f, fill=(18, 12, 4, 255),
               anchor="rm", **_kw())
    _tag(base, s, accent, y=y0 - int(56 * s), x_right=x1)


def _band(base, lines, s, pal):
    W, H = base.size
    accent = pal["accent"]
    band_h = int(H * 0.31)
    y0 = H - band_h
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    band_rgb = pal["band"]
    for i in range(band_h):
        a = int(238 * min(1.0, (i / max(band_h * 0.35, 1)) ** 0.8))
        dl.line([(0, y0 + i), (W, y0 + i)], fill=band_rgb + (a,))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    d.line([(0, y0), (W, y0)], fill=accent + (255,), width=max(4, int(6 * s)))
    f, lh = _fit(d, lines, W - int(124 * s), band_h - int(60 * s), int(110 * s), int(48 * s))
    total = lh * len(lines)
    top = y0 + (band_h - total) // 2
    for i, ln in enumerate(lines):
        y = top + i * lh + lh // 2
        fill = pal["second"] if (i == len(lines) - 1 and len(lines) > 1) else pal["title"]
        d.text((W - int(62 * s), y), _ar(ln), font=f, fill=fill + (255,),
               anchor="rm", **_kw())


def _outline(base, lines, s, pal):
    W, H = base.size
    accent = pal["accent"]
    d = ImageDraw.Draw(base)
    f, lh = _fit(d, lines, W - int(124 * s), int(H * 0.31), int(112 * s), int(46 * s))
    total = lh * len(lines)
    top = H - int(42 * s) - total
    for i, ln in enumerate(lines):
        y = top + i * lh + lh // 2
        fill = pal["second"] if (i == len(lines) - 1 and len(lines) > 1) else pal["title"]
        sw = max(int(6 * s), int(f.size * 0.10))
        d.text((W - int(62 * s) + 6, y + 8), _ar(ln), font=f, fill=(0, 0, 0, 190),
               anchor="rm", stroke_width=sw + 6, stroke_fill=(0, 0, 0, 190), **_kw())
        d.text((W - int(62 * s), y), _ar(ln), font=f, fill=fill + (255,),
               anchor="rm", stroke_width=sw, stroke_fill=(0, 0, 0, 255), **_kw())
    _tag(base, s, accent, y=top - int(66 * s), x_right=W - int(60 * s))


def make_cover(bg_path, lines, out_path, variant=None, platform="youtube",
               badge_text=BADGE_TEXT, mood="gold"):
    """يبني الغلاف ويحفظه. بيرجع المسار. بيرمي لو ماقدرش يحفظ.

    bg_path: أي صورة — مشهد فيديو، مشهد رسم متحرك، أو صورة مولّدة.
    mood: gold | warm | night | sea — بيغيّر الألوان بس، مش الشكل.
    """
    size = SIZES.get(platform, SIZES["youtube"])
    s = size[0] / 1280.0
    lines = [ln for ln in (lines or []) if str(ln).strip()] or split_lines("فيديو جديد")
    variant = variant or VARIANT
    pal = palette(mood)
    base = _prep_bg(bg_path, size)
    if variant == "goldbar":
        _scrim(base, 120, 0.45)
        _badge(base, s, pal["accent"], badge_text)
        _goldbar(base, lines, s, pal)
    elif variant == "outline":
        _scrim(base, 215, 0.66)
        _badge(base, s, pal["accent"], badge_text)
        _outline(base, lines, s, pal)
    else:
        _scrim(base, 120, 0.45)
        _badge(base, s, pal["accent"], badge_text)
        _band(base, lines, s, pal)
    out = base.convert("RGB")
    out.save(out_path, quality=92, optimize=True, subsampling=1)
    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError("cover produced no file")
    return out_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 4:
        print("usage: python -m autovideo.media.cover bg.jpg 'سطر١|سطر٢' out.jpg [band|goldbar|outline] [gold|warm|night|sea]")
        raise SystemExit(1)
    print(make_cover(sys.argv[1], sys.argv[2].split("|"), sys.argv[3],
                     sys.argv[4] if len(sys.argv) > 4 else None,
                     mood=sys.argv[5] if len(sys.argv) > 5 else "gold"))
