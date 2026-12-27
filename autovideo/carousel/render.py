"""ريندرر الكاروسيل: ستايل واحد لكل الشرائح، هامش آمن، ولف النص.

اللي كان بيحصل (عيّنة ٢٧ ديسمبر): الرسم بيروح على `quotes.lib.render_pil`،
اللي معمول لحكمة واحدة: نص في سطر طويل بيتقطع عند حرف الحافة، وستايل بيتغير
من خلفية لخلفية (نص أبيض على صورة مرة، نص أسود على ورق قديم مرة). الكاروسيل
لازم يبان مجموعة واحدة، فده ريندرر مستقل بقواعد ثابتة:

- ١٠٨٠×١٠٨٠، والخلفية بتتقص مربع من النص.
- تعتيم موحّد فوق كل خلفية (نفس النسبة لكل الشرائح) عشان التباين والستايل.
- النص أبيض بخط نسخي، ملفوف على ٢-٣ سطور، وعرضه مقاس فعليًا بـtextbbox قبل
  الرسم (مش تقدير)، والخط بيصغر لحد ما يدخل جوه الهامش الآمن.
- شريط داكن (alpha) تحت النص عشان الخلفيات المزدحمة.
- غلاف بأول الشريحة وCTA بآخرها.
"""
import os

from PIL import Image, ImageDraw, ImageFont, ImageStat

from autovideo import config

SIZE = 1080
MARGIN = 96                     # الهامش الآمن من كل ناحية
MAX_TEXT_WIDTH = SIZE - 2 * MARGIN
MAX_LINES = 3
OVERLAY = 0.30                  # تعتيم موحّد فوق الخلفية
BAND_ALPHA = 120                # شريط تحت النص
WHITE = (255, 255, 255)
ACCOUNT = "حكايات النور"
# سطر الغلاف الثابت: الغلاف اسم الحساب بس، والحكم تبدأ من شريحة ٢.
COVER_TAGLINE = "وقفة مع حكمة"

FONT_CANDIDATES = ("NotoNaskhArabic.ttf", "Amiri-Bold.ttf")


def _font_path(name=None):
    """أول خط موجود من assets/fonts، وإلا خط النظام."""
    base = os.path.join(config.BASE, "assets", "fonts")
    for cand in ([name] if name else []) + list(FONT_CANDIDATES):
        path = os.path.join(base, cand)
        if os.path.isfile(path):
            return path
    import glob
    for pat in ("NotoNaskhArabic*", "*Arabic*"):
        hits = glob.glob("/usr/share/fonts/**/" + pat + ".ttf", recursive=True)
        if hits:
            return hits[0]
    return None


def _shaped(text):
    """تشكيل عربي لو libraqm مش موجود (PIL بيتعامل معاه لو موجود)."""
    try:
        from PIL import features
        if features.check("raqm"):
            return text, {"direction": "rtl", "language": "ar"}
    except Exception:
        pass
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text)), {}
    except Exception:
        return text, {}


def _background(path):
    """قص مربع + تعتيم موحّد. بيرجع صورة RGB ١٠٨٠×١٠٨٠."""
    im = Image.open(path).convert("RGB")
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2,
                  (im.width + s) // 2, (im.height + s) // 2)).resize((SIZE, SIZE))
    return Image.blend(im, Image.new("RGB", (SIZE, SIZE), (0, 0, 0)), OVERLAY)


def _wrap(draw, text, font, max_width, kw):
    """لف النص لعرض أقصى، بقياس فعلي مش تقدير."""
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


def _fit(draw, text, font_path, start=76, low=38):
    """أصغر خط بيخلي النص يدخل في الهامش الآمن و≤MAX_LINES سطور."""
    size = start
    while size >= low:
        font = ImageFont.truetype(font_path, size)
        lines = _wrap(draw, text, font, MAX_TEXT_WIDTH, _shaped("")[1])
        widest = 0
        for line in lines:
            shown, k = _shaped(line)
            box = draw.textbbox((0, 0), shown, font=font, **k)
            widest = max(widest, box[2] - box[0])
        if len(lines) <= MAX_LINES and widest <= MAX_TEXT_WIDTH:
            return font, lines, size
        size -= 4
    font = ImageFont.truetype(font_path, low)
    return font, _wrap(draw, text, font, MAX_TEXT_WIDTH, _shaped("")[1]), low


def _draw_block(draw, lines, font, size, center_y, band=True):
    """يرسم النص في النص، بشريط داكن تحته، ويرجع ارتفاع البلوك."""
    kw = _shaped("")[1]
    lh = int(size * 1.55)
    widths = []
    for line in lines:
        shown, k = _shaped(line)
        box = draw.textbbox((0, 0), shown, font=font, **k)
        widths.append(box[2] - box[0])
    block_h = lh * len(lines)
    if band:
        pad_x, pad_y = 46, 34
        w = min(SIZE - 24, max(widths) + 2 * pad_x) if widths else SIZE - 24
        top = center_y - block_h // 2 - pad_y
        bottom = center_y + block_h // 2 + pad_y
        layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(
            ((SIZE - w) // 2, top, (SIZE + w) // 2, bottom),
            radius=28, fill=(0, 0, 0, BAND_ALPHA))
        return layer, block_h
    return None, block_h


def render_slide(text, out, bg_path, font_path=None, role="body"):
    """شريحة واحدة: نص + خلفية + ستايل موحّد. بيرجع المسار."""
    font_path = font_path or _font_path()
    if not font_path:
        raise RuntimeError("مفيش خط عربي متاح للكاروسيل")
    im = _background(bg_path)
    draw = ImageDraw.Draw(im)
    kw = _shaped("")[1]

    if role == "cover":
        name = ACCOUNT
        sub = str(text or "").strip() or COVER_TAGLINE
        f_big = ImageFont.truetype(font_path, 104)
        f_sub = ImageFont.truetype(font_path, 46)
        lines_sub = _wrap(draw, sub, f_sub, MAX_TEXT_WIDTH, kw)[:2]
        layer, _ = _draw_block(draw, [name] + lines_sub, f_big, 104, SIZE // 2)
        # شريط أوسع يغطي السطرين
        layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        block_h = int(104 * 1.55) + int(46 * 1.55) * len(lines_sub)
        w = SIZE - 2 * 40
        top = SIZE // 2 - block_h // 2 - 40
        ImageDraw.Draw(layer).rounded_rectangle(
            (40, top, SIZE - 40, SIZE // 2 + block_h // 2 + 40),
            radius=28, fill=(0, 0, 0, BAND_ALPHA))
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
        draw = ImageDraw.Draw(im)
        y = top + 40 + int(104 * 1.55) // 2
        shown, k = _shaped(name)
        draw.text((SIZE // 2, y), shown, font=f_big, fill=WHITE, anchor="mm", **k)
        y += int(104 * 1.55) // 2 + int(46 * 1.55) // 2 + 6
        for line in lines_sub:
            shown, k = _shaped(line)
            draw.text((SIZE // 2, y), shown, font=f_sub, fill=WHITE, anchor="mm", **k)
            y += int(46 * 1.55)
        im.save(out, quality=92)
        return out

    if role == "cta":
        f_big = ImageFont.truetype(font_path, 92)
        f_small = ImageFont.truetype(font_path, 46)
        main = str(text or "تابعونا للمزيد").strip()
        lines_main = _wrap(draw, main, f_big, MAX_TEXT_WIDTH, kw)
        block_h = int(92 * 1.55) * len(lines_main) + int(46 * 1.55) * 2
        layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        top = SIZE // 2 - block_h // 2 - 36
        ImageDraw.Draw(layer).rounded_rectangle(
            (40, top, SIZE - 40, SIZE // 2 + block_h // 2 + 36),
            radius=28, fill=(0, 0, 0, BAND_ALPHA))
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
        draw = ImageDraw.Draw(im)
        y = top + 36 + int(92 * 1.55) // 2
        for line in lines_main:
            shown, k = _shaped(line)
            draw.text((SIZE // 2, y), shown, font=f_big, fill=WHITE, anchor="mm", **k)
            y += int(92 * 1.55)
        y += 6
        for line in (ACCOUNT, "كل يوم حكمة جديدة"):
            shown, k = _shaped(line)
            draw.text((SIZE // 2, y), shown, font=f_small, fill=WHITE, anchor="mm", **k)
            y += int(46 * 1.55)
        im.save(out, quality=92)
        return out

    font, lines, size = _fit(draw, text, font_path)
    layer, block_h = _draw_block(draw, lines, font, size, SIZE // 2)
    if layer is not None:
        im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
        draw = ImageDraw.Draw(im)
    y = SIZE // 2 - (len(lines) - 1) * int(size * 1.55) / 2
    for line in lines:
        shown, k = _shaped(line)
        draw.text((SIZE // 2, y), shown, font=font, fill=WHITE, anchor="mm", **k)
        y += int(size * 1.55)
    im.save(out, quality=92)
    return out
