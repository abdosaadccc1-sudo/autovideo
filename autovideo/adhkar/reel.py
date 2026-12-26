"""رسم صورة الذكر (1080×1920) للريلز."""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from autovideo import config
from autovideo.media import brand

W, H = 1080, 1920
FONTS = os.path.join(config.BASE, "fonts")

# التصميم المعتمد من المستخدم (M-035/M-036): ليل هادي، إطار غامق شفاف
# بحد دهبي، عنوان دهبي، نص أبيض واضح، وعداد تكرار في كبسولة دهبية.
DEFAULT_STYLE = {"color": "#ffffff", "size": 75, "pos": "center", "ov": 0,
                 "font": "Amiri", "frame": True, "box": True, "night": True}
GOLD = (255, 225, 160)
VERSE = ("وَاذْكُر رَّبَّكَ فِي نَفْسِكَ تَضَرُّعًا وَخِيفَةً وَدُونَ الْجَهْرِ "
         "مِنَ الْقَوْلِ بِالْغُدُوِّ وَالْآصَالِ وَلَا تَكُن مِّنَ الْغَافِلِينَ")
VERSE_REF = "الأعراف 205"


def wrap(font, text, maxw):
    words = text.split()
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if cur and font.getlength(test, direction="rtl", language="ar") > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def wrap_text_for_image(text, max_chars=28):
    """تقسيم النص لسطور بعدد حروف تقريبي (مش قياس فعلي)."""
    words = text.split()
    lines, current = [], ""
    for word in words:
        if len(current) + len(word) <= max_chars:
            current += word + " "
        else:
            if current.strip():
                lines.append(current.strip())
            current = word + " "
    if current.strip():
        lines.append(current.strip())
    return "\n".join(lines)


def _default_bg():
    """الخلفية اللي المستخدم اختارها في اللوحة، أو None لو مفيش."""
    try:
        from autovideo.adhkar import bg
        return bg.pick_for_reel()
    except Exception:
        return None, None


def _fonts_dir(fonts_dir=None):
    return fonts_dir or FONTS


def _pick_font(family, fonts_dir):
    reg = os.path.join(fonts_dir, "Amiri-Regular.ttf")
    bold = os.path.join(fonts_dir, "Amiri-Bold.ttf")
    if not os.path.isfile(bold):
        bold = reg
    cairo = os.path.join(fonts_dir, "Cairo-Regular.ttf")
    if not os.path.isfile(cairo):
        cairo = reg
    fpath = bold
    for suf in ("-Bold.ttf", "-Regular.ttf"):
        cand = os.path.join(fonts_dir, str(family).replace(" ", "") + suf)
        if os.path.isfile(cand):
            fpath = cand
            break
    return fpath, cairo


def _night_bg():
    """خلفية ليل هادية مولّدة محليا (تدرج كحلي + هلال ونجوم) لو مفيش صورة."""
    import random as _r
    top, bottom = (6, 18, 38), (10, 42, 58)
    img = Image.new("RGBA", (W, H))
    px = img.load()
    for y in range(H):
        t = y / H
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,)
        for x in range(0, W, 4):
            for dx in range(4):
                px[x + dx, y] = c
    d = ImageDraw.Draw(img)
    rng = _r.Random(205)
    for _ in range(220):
        x, y = rng.randrange(W), rng.randrange(int(H * 0.55))
        r = rng.choice((1, 1, 2))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 240, rng.randrange(90, 220)))
    d.ellipse((W - 260, 90, W - 130, 220), fill=(255, 238, 190, 255))
    d.ellipse((W - 225, 75, W - 105, 205), fill=top + (255,))
    return img


def make_image(category, text, count, path, bg_fn=None, style=None,
               fonts_dir=None, stamp_fn=None, base_dir=None):
    """يرسم صورة الذكر ويحفظها في path. بيرجع (عدد السطور, حجم الخط).

    التصميم المعتمد الوحيد: صورة full-bleed، والنص فوقها بخط كبير في وسط
    الكادر، وتعتيم ناعم ورا النص بس، وهامش ٨٠٪ من العرض. مفيش مسار قديم.
    """
    brand.assert_no_old_name(category, text)
    from . import card_full
    base_dir = base_dir or config.BASE
    bgs = [os.path.join(base_dir, "bg", "sq-desert.jpg"),
           os.path.join(base_dir, "bg", "sq-arch.jpg")]
    bgs = [b for b in bgs if os.path.isfile(b)]
    if not bgs:
        raise RuntimeError("مفيش خلفيات bg/sq-desert.jpg و bg/sq-arch.jpg")
    idx = int(index or 0)
    job = {
        "kind": "vt",
        "bg": bgs[idx % len(bgs)],
        "out": path,
        "page": ("%d من %d" % (idx + 1, total)) if total else "",
        "kicker": ("%d · %s" % (idx + 1, category)) if total else category,
        "title": category,
        "text": text,
    }
    card_full.build(job)
    return (0, 0)
    bg_fn = bg_fn or _default_bg
    stamp_fn = stamp_fn or brand.stamp
    base_dir = base_dir or config.BASE
    fonts_dir = _fonts_dir(fonts_dir)

    try:
        bgp, st = bg_fn()
    except Exception:
        bgp, st = None, None

    s = dict(DEFAULT_STYLE)
    s.update(st or {})
    if style:
        s.update(style)

    fpath, cairo_font = _pick_font(s["font"], fonts_dir)

    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

    col = rgb(s["color"])
    lum = (0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]) / 255
    dark = lum < 0.5

    if bgp and os.path.exists(bgp):
        img = ImageOps.fit(Image.open(bgp).convert("RGBA"), (W, H), Image.Resampling.LANCZOS)
    else:
        old = os.path.join(base_dir, "background.jpg")
        if os.path.exists(old):
            img = ImageOps.fit(Image.open(old).convert("RGBA"), (W, H), Image.Resampling.LANCZOS)
        elif s.get("night"):
            img = _night_bg()
        else:
            raise RuntimeError("مفيش خلفيات في adhkar_bgs")

    ov = int(s.get("ov", 0))
    if ov > 0:
        c = (255, 255, 255) if dark else (0, 0, 0)
        img = Image.alpha_composite(img, Image.new("RGBA", (W, H), c + (int(255 * ov / 100),)))

    max_width = W - 240
    n = len(text)
    cap = 45 if n > 800 else 55 if n > 500 else 65 if n > 250 else 110
    font_size = min(int(s["size"]), cap)
    dd = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def wrap_lines(fb):
        lines, cur = [], ""
        for w in text.split():
            t = cur + " " + w if cur else w
            bb = dd.textbbox((0, 0), t, font=fb, direction="rtl", language="ar")
            if (bb[2] - bb[0]) <= max_width:
                cur = t
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    while True:
        fbody = ImageFont.truetype(fpath, font_size)
        lines = wrap_lines(fbody)
        if len(lines) * int(font_size * 1.5) <= H * 0.55 or font_size <= 30:
            break
        font_size -= 2

    line_height = int(font_size * 1.5)
    pad = 60
    box_w = max_width + pad * 2
    box_h = len(lines) * line_height + pad * 2
    cy = {"top": 0.27, "center": 0.5, "bottom": 0.73}.get(s["pos"], 0.5) * H
    box_x = (W - box_w) // 2
    box_y = int(min(max(cy - box_h / 2, 300), H - 220 - box_h))

    if s.get("box"):
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fill = (5, 20, 35, 150)
        ImageDraw.Draw(overlay).rounded_rectangle(
            (box_x, box_y, box_x + box_w, box_y + box_h), radius=60, fill=fill,
            outline=GOLD + (180,), width=3)
        img = Image.alpha_composite(img, overlay)

    if s.get("frame"):
        fo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(fo).rectangle((40, 40, W - 40, H - 40), outline=GOLD + (120,), width=3)
        img = Image.alpha_composite(img, fo)

    d = ImageDraw.Draw(img)
    d.text((W // 2, 180), category, font=ImageFont.truetype(fpath, 80), fill=GOLD,
           anchor="mm", direction="rtl", language="ar")
    for i, line in enumerate(lines):
        d.text((W // 2, box_y + pad + i * line_height), line, font=fbody, fill=col,
               anchor="ma", direction="rtl", language="ar")
    label = "مرة واحدة" if count <= 1 else f"تُقال {count} مرات"
    pill_y = box_y + box_h + 40
    d.rounded_rectangle((W // 2 - 170, pill_y, W // 2 + 170, pill_y + 84),
                        radius=42, fill=(255, 215, 140, 235))
    d.text((W // 2, pill_y + 14), label,
           font=ImageFont.truetype(cairo_font, 42), fill=(20, 40, 60),
           anchor="ma", direction="rtl", language="ar")
    img.convert("RGB").save(path)
    try:
        stamp_fn(path)
    except Exception as e:
        print("⚠️ فشل ختم الهوية:", e)
    return len(lines), font_size
