"""كارت الذكر فوق الصورة بالكامل: خلفية full-bleed + تعتيم ناعم ورا النص بس."""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .card import (CREAM, FONTS, GOLD, SIZES, WHITE, block_height, cairo,
                   draw_block, font, frame, glow_text, grain, ornament, vgrad,
                   watermark_row, wrap)

# خط النص المشكّل. Amiri في نسخة الريبو بيرصّ الحركات بعيد عن الحروف
# («اللَّهُمَّ» بتطلع الحركات متفرّقة فوق السطر) — ٢٩ ديسمبر: عبود رفض الشكل
# ده. Noto Naskh Arabic بيرصّها ملزوقة بالحرف زي ما هي في المصحف.
BODY_FONTS = (
    os.path.join(os.path.dirname(FONTS), "assets", "fonts", "NotoNaskhArabic.ttf"),
    os.path.join(FONTS, "NotoNaskhArabic.ttf"),
)


def body_font(size):
    """خط جسم الكارت: Noto Naskh لو موجود، وإلا Amiri زي الأول."""
    for path in BODY_FONTS:
        if os.path.isfile(path):
            return ImageFont.truetype(path, size)
    return font("Amiri-Regular.ttf", size)


def _cover(path, size):
    W, H = size
    im = Image.open(path).convert("RGB")
    sw, sh = im.size
    target = W / H
    if sw / sh > target:
        nw = int(sh * target)
        im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / target)
        im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    return im.resize((W, H), Image.LANCZOS)


def _scrim(canvas, top, bottom, peak=150):
    """تعتيم ناعم ورا النص: تدرّج بيقوى في النص ويخفّ عند الحواف."""
    W, H = canvas.size
    h = bottom - top
    g = Image.new("L", (1, h))
    for i in range(h):
        t = i / max(1, h - 1)
        k = 1 - abs(t - 0.5) * 2          # 0 عند الحافة، 1 في النص
        g.putpixel((0, i), int(peak * (k ** 0.75)))
    layer = Image.new("RGBA", (W, h), (4, 6, 12, 255))
    layer.putalpha(g.resize((W, h)))
    canvas.alpha_composite(layer, (0, top))


def build(job):
    if not job.get("text"):
        # الغلاف: نفس تصميم الكارت المعتمد (صورة أعلى + عنوان + سطر تحت)
        from .card import build as _cover_build
        return _cover_build(job)
    W, H = SIZES[job.get("kind", "vt")]
    canvas = _cover(job["bg"], (W, H)).convert("RGBA")
    # تعتيم عام خفيف عشان الصورة تفضل ظاهرة
    canvas.alpha_composite(Image.new("RGBA", (W, H), (4, 6, 12, 78)))

    box = (60, 60, W - 60, H - 150)
    radius = 34
    frame(canvas, box, radius, fill_alpha=0)

    kicker_y = 700
    title_top = 764
    if job.get("kicker"):
        kf = cairo(40, "SemiBold")
        glow_text(canvas, (W // 2, kicker_y), job["kicker"], kf, (*CREAM, 235), radius=12)

    tf = font("Amiri-Bold.ttf", 96)
    glow_text(canvas, (W // 2, title_top), job["title"], tf, GOLD, radius=22)
    asc, desc = tf.getmetrics()
    title_bottom = title_top + int((asc + desc) * 1.0)

    orn_y = title_bottom + 40
    ornament(canvas, W // 2, orn_y, half=170)

    body_top = orn_y + 70
    inner_bottom = box[3] - 96          # مسافة أمان فوق العدّاد والعلامة
    body_h = inner_bottom - body_top
    _scrim(canvas, orn_y - 40, inner_bottom + 40, peak=158)

    body_max_w = int(W * 0.80)
    bsize, blh = 104, 2.0
    widest = 0
    for lh_try in (2.0, 1.86, 1.74, 1.62):
        bsize, blh = 104, lh_try
        while bsize > 40:
            bf = body_font(bsize)
            blines = wrap(job["text"], bf, body_max_w)
            widest = max(bf.getbbox(l)[2] - bf.getbbox(l)[0] for l in blines)
            if widest <= body_max_w and block_height(blines, bsize, blh) <= body_h:
                break
            bsize -= 2
        if widest <= body_max_w and block_height(blines, bsize, blh) <= body_h:
            break
    bf = body_font(bsize)
    blines = wrap(job["text"], bf, body_max_w)
    bh = block_height(blines, bsize, blh)
    y = body_top + max(0, (body_h - bh) // 2)
    draw_block(canvas, blines, bf, bsize, blh, y, WHITE)

    band = vgrad((W, H), 0, 175, (4, 7, 13)).crop((0, H - 90 - 34, W, H))
    canvas.alpha_composite(band, (0, H - 90 - 34))
    watermark_row(canvas, H - 90, size=34)
    if job.get("page"):
        pf = cairo(28, "SemiBold")
        ImageDraw.Draw(canvas).text((box[0] + 26, box[3] - 54), job["page"], font=pf,
                                    fill=(*GOLD, 170), anchor="la",
                                    direction="rtl", language="ar")
    canvas = grain(canvas)
    os.makedirs(os.path.dirname(job["out"]), exist_ok=True)
    canvas.convert("RGB").save(job["out"], quality=95, subsampling=1)
    return job["out"]
