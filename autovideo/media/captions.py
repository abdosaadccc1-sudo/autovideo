"""كابشن الفيديو: بيتطبع PNG بـPIL بدل ما ffmpeg يحبكه.

ليه؟ libass (subtitles filter) بيعمل شكل عربي صحيح، بس مابيديش تحكم في
الظل الناعم ولا في الباند المتدرّج ورا النص. PIL مع libraqm (direction=rtl,
language=ar) بيشكّل الحروف ويوصّلها ويحافظ على التشكيل، فبنرسم النص مرة
واحدة لكل كيوب ونركّبه على المشهد بـoverlay في وقته.
"""
import os
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from autovideo import config
from autovideo.clips.timeline import parse_vtt

WHITE = (255, 252, 245)
MAX_WIDTH_RATIO = 0.78
MAX_LINES = 2
MAX_SIZE_PX = 110      # أقصى مقاس على كادر 1080 (بيتناسب مع العرض)
GROW_CAP_RATIO = 0.115  # سقف التكبير: السطر يوصل ٧٨٪ من العرض، ومش أكتر من كده ارتفاعًا
MIN_SIZE_PX = 64
FONT_CANDIDATES = (
    os.path.join(config.BASE, "fonts", "Amiri-Bold.ttf"),
    os.path.join(config.BASE, "font.ttf"),
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
)


def font_path():
    for p in FONT_CANDIDATES:
        if p and os.path.exists(p):
            return p
    return None


def _font(size):
    path = font_path()
    if not path:
        return None
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return None


def _wrap(draw, text, font, max_w, max_lines=MAX_LINES):
    """يقسّم النص لأسطر بعرض أقصى، وبيرجع None لو مش ممكن في max_lines."""
    words = [w for w in str(text).split() if w]
    if not words:
        return None
    lines, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and draw.textlength(trial, font=font) > max_w:
            lines.append(" ".join(cur))
            cur = [w]
            if len(lines) >= max_lines:
                return None
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    if len(lines) > max_lines:
        return None
    return lines


def _balance(draw, text, font, max_w, lines):
    """يوازن سطرين: يقسّم عند أقرب نقطة لنص الطول بدل ما يسيب كلمة يتيمة."""
    words = str(text).split()
    if len(lines) != 2 or len(words) < 3:
        return lines
    best = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        wa = draw.textlength(a, font=font)
        wb = draw.textlength(b, font=font)
        if wa <= max_w and wb <= max_w:
            score = max(wa, wb)
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else lines


def render(text, width=1080, height=1920, cfg=None):
    """صورة RGBA بحجم الكادر فيها الكابشن، أو None لو مفيش خط/نص."""
    text = (text or "").strip()
    if not text:
        return None
    if _font(24) is None:
        return None
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    max_w = int(width * MAX_WIDTH_RATIO)
    cap_px = max(1, int(width * MAX_SIZE_PX / 1080.0))
    min_px = max(1, int(width * MIN_SIZE_PX / 1080.0))
    probe = ImageDraw.Draw(im)
    ref = _font(100)
    if ref is None:
        return None
    # المقاس اللي بيخلي النص في سطر واحد ياخد ٧٨٪ من العرض
    one = probe.textlength(text, font=ref)
    if one <= 0:
        return None
    size = int(100 * max_w / one)
    lines = None
    if min(size, cap_px) >= min_px:
        # سطر واحد هو الأصل: بنقصّ على السقف بس، ومابنلفّش
        size = min(size, cap_px)
        font = _font(size)
        if font is None:
            return None
        if probe.textlength(text, font=font) <= max_w:
            lines = [text]
    if lines is None:
        # الجملة طويلة: سطرين، والمقاس من أطول سطر فيهم (برضه بحد أقصى السقف)
        size = cap_px
        font = _font(size)
        if font is None:
            return None
        lines = _wrap(probe, text, font, max_w)
        while not lines and size > min_px:
            size = int(size * 0.92)
            font = _font(size)
            lines = _wrap(probe, text, font, max_w) if font else None
        if not lines:
            return None
        lines = _balance(probe, text, font, max_w, lines)
        longest = max(probe.textlength(l, font=font) for l in lines)
        if longest > 0:
            grown = min(cap_px, int(size * (max_w / longest)))
            if grown > size:
                f2 = _font(grown)
                l2 = _wrap(probe, text, f2, max_w) if f2 else None
                if l2:
                    size, font, lines = grown, f2, _balance(probe, text, f2, max_w, l2)
    line_h = int(size * 1.45)
    block_h = line_h * len(lines)
    center_y = int(height * 0.76)
    top = center_y - block_h // 2

    # النص بيتطبع في طبقة لوحده، والباند والظل بيتحسبوا من حدود الحبر الفعلية
    # (getbbox) مش من width/2: العربي RTL، ومركز الصندوق مش مركز الحروف،
    # فالحساب بالعرض كان بيزحّ الباند ويطلّع آخر حرف برّه.
    text_layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    td = ImageDraw.Draw(text_layer)
    for n, line in enumerate(lines):
        y = top + n * line_h + line_h // 2
        td.text((width // 2, y), line, font=font, fill=WHITE, anchor="mm",
                direction="rtl", language="ar", align="center")
    ink = text_layer.getbbox()
    if not ink:
        return None

    pad_x, pad_y = int(size * 0.7), int(size * 0.45)
    band = Image.new("RGBA", im.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rounded_rectangle([ink[0] - pad_x, ink[1] - pad_y,
                          ink[2] + pad_x, ink[3] + pad_y],
                         radius=int(size * 0.5), fill=(0, 0, 0, 170))
    band = band.filter(ImageFilter.GaussianBlur(20))
    im = Image.alpha_composite(im, band)

    # ظل ناعم: نفس شكل الحبر، مزحوط لتحت ومبلور
    dy = max(4, size // 8)
    mask = Image.new("L", im.size, 0)
    mask.paste(text_layer.split()[3], (0, dy))
    mask = mask.filter(ImageFilter.GaussianBlur(10))
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 210), (0, 0), mask)
    im = Image.alpha_composite(im, shadow)

    im = Image.alpha_composite(im, text_layer)
    return im


def overlays(work, i, width=1080, height=1920, cfg=None):
    """[(png, start, end)] لكيوبات المشهد i. فاضية لو مفيش vtt أو خط."""
    vtt = os.path.join(work, "%d.vtt" % i)
    if not os.path.exists(vtt):
        return []
    try:
        with open(vtt, encoding="utf-8") as f:
            cues = parse_vtt(f.read())
    except OSError:
        return []
    out = []
    for k, (start, end, text) in enumerate(cues):
        if end <= start:
            continue
        im = render(text, width, height, cfg)
        if im is None:
            return []
        path = os.path.join(work, "cap_%d_%d.png" % (i, k))
        im.save(path)
        out.append((path, start, end))
    return out
