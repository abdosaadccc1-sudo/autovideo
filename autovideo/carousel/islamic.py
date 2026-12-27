"""ريندرر الكاروسيل الإسلامي: ٣ ستايلات، كلهم مرسومين محليًا بـPIL.

مفيش أي توليد بالموديلات هنا: كل حاجة أشكال ومتدرجات ونصوص مرسومة.

- "a" أخضر غامق + ذهبي: خلفية خضراء، إطار أرابيسك ذهبي مزدوج، زخرفة نباتية
  في الأركان، والآية بلون ذهبي فاتح.
- "b" مخطوطة: ورق كريمي بحبيبات خفيفة، إطار بني-ذهبي مزدوج، الآية بخط أميري
  أسود، وفاصل مزخرف تحت الآية.
- "c" كحلي هندسي: تدرج كحلي، نمط نجوم إسلامي بشفافية منخفضة، والآية ذهبية
  وفاصل رفيع تحتها.

القواعد المشتركة: ١٠٨٠×١٠٨٠، هامش آمن ٩٦ بكسل، لف النص مقاس فعليًا بـtextbbox
(مش تقدير)، خط عربي واحد (Amiri) والتشكيل محفوظ، وتباين عالي.
"""
import os
import random

from PIL import Image, ImageDraw, ImageFont

from autovideo import config
from autovideo.carousel.render import _shaped

SIZE = 1080
MARGIN = 96
MAX_W = SIZE - 2 * MARGIN
ACCOUNT = "حكايات النور"

STYLES = ("a", "b", "c")

TAGLINES = {"a": "وقفة مع آية", "b": "وقفة مع آية", "c": "وقفة مع آية"}

PALETTE = {
    "a": {"bg": (11, 61, 46), "glow": (22, 96, 72), "frame": (201, 162, 39),
          "frame2": (150, 118, 26), "verse": (246, 227, 175), "body": (245, 245, 240),
          "sub": (201, 162, 39), "cta": (246, 227, 175)},
    "b": {"bg": (244, 234, 213), "glow": (250, 244, 231), "frame": (139, 94, 52),
          "frame2": (201, 162, 39), "verse": (30, 17, 8), "body": (43, 27, 14),
          "sub": (139, 94, 52), "cta": (30, 17, 8)},
    "c": {"bg": (10, 23, 51), "glow": (22, 48, 95), "frame": (201, 162, 39),
          "frame2": (232, 199, 102), "verse": (232, 199, 102), "body": (242, 242, 242),
          "sub": (232, 199, 102), "cta": (232, 199, 102)},
}


def _font(kind, size):
    base = os.path.join(config.BASE, "assets", "fonts")
    name = "Amiri-Bold.ttf" if kind == "bold" else "Amiri-Regular.ttf"
    path = os.path.join(base, name)
    if not os.path.isfile(path):
        path = os.path.join(base, "NotoNaskhArabic.ttf")
    return ImageFont.truetype(path, size)


def _wrap(draw, text, font, max_width):
    kw = _shaped("")[1]
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        shown, k = _shaped(trial)
        box = draw.textbbox((0, 0), shown, font=font, **k)
        if box[2] - box[0] <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, text, kind, start, low, max_lines, max_width=MAX_W):
    size = start
    while size >= low:
        font = _font(kind, size)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines, size
        size -= 4
    font = _font(kind, low)
    return font, _wrap(draw, text, font, max_width), low


def _draw_center(draw, lines, font, size, y0, color):
    kw = _shaped("")[1]
    y = y0
    for line in lines:
        shown, k = _shaped(line)
        draw.text((SIZE // 2, y), shown, font=font, fill=color, anchor="mm", **k)
        y += int(size * 1.5)
    return y


def _block_height(size, n_lines):
    return int(size * 1.5) * n_lines


# ---------------------------------------------------------------- الخلفيات

def _background(style):
    pal = PALETTE[style]
    im = Image.new("RGB", (SIZE, SIZE), pal["bg"])

    if style == "a":
        # وهج خفيف في النص عشان العين ترتاح على النص
        glow = Image.new("L", (SIZE, SIZE), 0)
        g = ImageDraw.Draw(glow)
        for i in range(18):
            r = int(SIZE * 0.62) - i * 26
            g.ellipse((SIZE // 2 - r, SIZE // 2 - r, SIZE // 2 + r, SIZE // 2 + r),
                      fill=8 + i * 3)
        im = Image.composite(Image.new("RGB", (SIZE, SIZE), pal["glow"]), im, glow)
    elif style == "b":
        # حبيبات ورق خفيفة، ببذرة ثابتة عشان النتيجة تبقى قابلة للتكرار
        layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rnd = random.Random(7)
        for _ in range(2600):
            x, y = rnd.randrange(SIZE), rnd.randrange(SIZE)
            v = rnd.choice([(120, 100, 70, 10), (90, 70, 45, 8), (255, 255, 255, 26)])
            d.point((x, y), fill=v)
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
    else:
        # تدرج كحلي عمودي + نمط نجوم إسلامي بشفافية منخفضة
        grad = Image.new("L", (1, SIZE))
        for y in range(SIZE):
            grad.putpixel((0, y), int(255 * y / SIZE))
        top = Image.new("RGB", (SIZE, SIZE), pal["bg"])
        bottom = Image.new("RGB", (SIZE, SIZE), pal["glow"])
        im = Image.composite(bottom, top, grad.resize((SIZE, SIZE)))
        layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        step = 180
        for gy in range(-step, SIZE + step, step):
            for gx in range(-step, SIZE + step, step):
                _star8(d, gx, gy, 46, (232, 199, 102, 26))
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
    return im


def _star8(draw, cx, cy, r, fill):
    """نجمة ثمانية (مربعين متداخلين) - وحدة النمط الهندسي."""
    for rot in (0, 45):
        pts = []
        for i in range(4):
            import math
            a = math.radians(rot + i * 90 + 45)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        draw.polygon(pts, outline=fill, fill=None)


def _frame(im, style):
    """الإطار والزخرفة حسب الستايل."""
    pal = PALETTE[style]
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    inset = 52
    w = 6 if style != "b" else 8
    d.rounded_rectangle((inset, inset, SIZE - inset, SIZE - inset), radius=18,
                        outline=pal["frame"] + (255,), width=w)
    d.rounded_rectangle((inset + 14, inset + 14, SIZE - inset - 14, SIZE - inset - 14),
                        radius=12, outline=pal["frame2"] + (255,), width=2)
    if style == "a":
        for cx, cy, sx, sy in ((inset + 10, inset + 10, 1, 1),
                               (SIZE - inset - 10, inset + 10, -1, 1),
                               (inset + 10, SIZE - inset - 10, 1, -1),
                               (SIZE - inset - 10, SIZE - inset - 10, -1, -1)):
            _corner_vine(d, cx, cy, sx, sy, pal["frame"])
    elif style == "b":
        for cx, cy in ((inset + 26, inset + 26), (SIZE - inset - 26, inset + 26),
                       (inset + 26, SIZE - inset - 26), (SIZE - inset - 26, SIZE - inset - 26)):
            _corner_flower(d, cx, cy, 18, pal["frame2"])
    return Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")


def _corner_vine(draw, cx, cy, sx, sy, color):
    """زخرفة نباتية بسيطة في الركن: قوس + وريقات."""
    c = color + (235,)
    draw.arc((cx - 46, cy - 46, cx + 46, cy + 46), start=0, end=90, fill=c, width=3)
    for i, (dx, dy) in enumerate(((30, 12), (12, 30), (44, 30), (30, 44))):
        r = 6 if i % 2 == 0 else 4
        draw.ellipse((cx + sx * dx - r, cy + sy * dy - r, cx + sx * dx + r, cy + sy * dy + r),
                     outline=c, width=2)


def _corner_flower(draw, cx, cy, r, color):
    c = color + (255,)
    for dx, dy in ((0, -r), (0, r), (-r, 0), (r, 0)):
        draw.ellipse((cx + dx - r // 2, cy + dy - r // 2, cx + dx + r // 2, cy + dy + r // 2),
                     outline=c, width=2)
    draw.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=c)


def _divider(draw, y, style, width=340):
    """فاصل مزخرف تحت الآية."""
    pal = PALETTE[style]
    c = pal["frame2"] + (255,)
    half = width // 2
    draw.line((SIZE // 2 - half, y, SIZE // 2 - 26, y), fill=c, width=2)
    draw.line((SIZE // 2 + 26, y, SIZE // 2 + half, y), fill=c, width=2)
    draw.polygon([(SIZE // 2, y - 11), (SIZE // 2 + 11, y), (SIZE // 2, y + 11),
                  (SIZE // 2 - 11, y)], outline=c, width=2)


# ---------------------------------------------------------------- الأدوار

def render(style, role, text, out, sub=""):
    """شريحة واحدة بالستايل المطلوب. role: cover | verse | body | cta."""
    if style not in STYLES:
        raise ValueError("ستايل مش معروف: %s" % style)
    pal = PALETTE[style]
    im = _background(style)
    im = _frame(im, style)
    draw = ImageDraw.Draw(im)

    if role == "cover":
        name_font = _font("bold", 108)
        tag_font = _font("regular", 52)
        tag = str(text or "").strip() or TAGLINES[style]
        block = _block_height(108, 1) + _block_height(52, 1) + 40
        y = SIZE // 2 - block // 2 + 54
        shown, k = _shaped(ACCOUNT)
        draw.text((SIZE // 2, y), shown, font=name_font, fill=pal["verse"], anchor="mm", **k)
        _divider(draw, y + 74, style, 300)
        shown, k = _shaped(tag)
        draw.text((SIZE // 2, y + 128), shown, font=tag_font, fill=pal["sub"],
                  anchor="mm", **k)

    elif role == "verse":
        font, lines, size = _fit(draw, text, "bold", 88, 52, 3)
        h = _block_height(size, len(lines))
        y = SIZE // 2 - h // 2 + size // 2
        _draw_center(draw, lines, font, size, y, pal["verse"])
        y_end = y + (len(lines) - 1) * int(size * 1.5)
        _divider(draw, y_end + 58, style)
        if sub:
            sub_font = _font("regular", 40)
            shown, k = _shaped(sub)
            draw.text((SIZE // 2, y_end + 116), shown, font=sub_font,
                      fill=pal["sub"], anchor="mm", **k)

    elif role == "cta":
        main = str(text or "تابعونا للمزيد").strip()
        font, lines, size = _fit(draw, main, "bold", 84, 48, 2)
        h = _block_height(size, len(lines))
        y = SIZE // 2 - h // 2 + size // 2 - 30
        _draw_center(draw, lines, font, size, y, pal["cta"])
        _divider(draw, y + (len(lines) - 1) * int(size * 1.5) + 58, style, 260)
        sub_font = _font("regular", 44)
        shown, k = _shaped(ACCOUNT)
        draw.text((SIZE // 2, y + (len(lines) - 1) * int(size * 1.5) + 122), shown,
                  font=sub_font, fill=pal["sub"], anchor="mm", **k)

    else:  # body
        font, lines, size = _fit(draw, text, "regular", 60, 34, 5)
        h = _block_height(size, len(lines))
        y = SIZE // 2 - h // 2 + size // 2
        _draw_center(draw, lines, font, size, y, pal["body"])

    im.save(out, quality=92)
    return out
