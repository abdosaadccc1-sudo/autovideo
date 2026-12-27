"""توقيع اسم القناة على الصور (الشعار النصي أسفل الصورة)."""
import json
import os

from PIL import Image, ImageDraw, ImageFont

from autovideo import config

FONT = os.path.join(config.BASE, "fonts", "Amiri-Bold.ttf")
DEFAULT_NAME = "حكايات النور"
OLD_NAME = "تعلم واكتشف"


def assert_no_old_name(*texts):
    """فحص مانع للنشر: الاسم القديم ممنوع في أي نص هيظهر للمشاهد."""
    for t in texts:
        if t and OLD_NAME in str(t):
            raise ValueError("الاسم القديم %r ظهر في مخرجات النشر - النشر موقوف"
                             % OLD_NAME)
    return True


def brand_name(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    name = cfg.get("brand_name") or DEFAULT_NAME
    # إعداد قديم لسه شايل الاسم القديم ما يعديش: الاسم المعتمد بس
    return DEFAULT_NAME if OLD_NAME in str(name) else name


def stamp(path, name=None, cfg=None, font_path=None):
    """يكتب اسم القناة أسفل الصورة ويحفظها في نفس المكان."""
    name = name or brand_name(cfg)
    assert_no_old_name(name)
    font_path = font_path or FONT
    im = Image.open(path).convert("RGBA")
    W, H = im.size
    size = max(30, int(W * 0.04))
    f = ImageFont.truetype(font_path, size)
    y = H - int(H * 0.04) - size // 2 if H <= W * 1.2 else H - 300
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.text((W // 2, y), name, font=f, fill=(255, 255, 255, 235), anchor="mm",
           direction="rtl", language="ar", stroke_width=3, stroke_fill=(0, 0, 0, 170))
    out = Image.alpha_composite(im, ov).convert("RGB")
    out.save(path, quality=93)
    return path


def overlay(name=None, width=1080, height=1920, font_path=None, cfg=None):
    """صورة PNG شفافة بحجم الفيديو فيها الاسم أسفل يمين، بمسافة أمان.

    ffmpeg drawtext مابيشكّلش العربي من غير harfbuzz: بيرسم الحروف مفكوكة
    وبيحسب عرض أقل من اللي بيترسم، فآخر حرف بيتقص على حرف الكادر. هنا
    الاسم بيترسم بـPIL (بيشكّل صح) مرة واحدة، والفيديو بيعمله overlay.
    """
    name = name or brand_name(cfg)
    assert_no_old_name(name)
    font_path = font_path or FONT
    # العلامة بتتقري على أي خلفية: كانت 0.021 (28px عند 720p) وصندوق أسود
    # شفاف 90/255، فعلى خلفية فاتحة (سما/صحراء) النص الأبيض كان بيختفي،
    # وفحص العلامة كان بيقع 4/12 في run 144.
    size = max(34, int(height * 0.026))
    font = ImageFont.truetype(font_path, size)
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    box = d.textbbox((0, 0), name, font=font, direction="rtl", language="ar",
                     stroke_width=1)
    tw, th = box[2] - box[0], box[3] - box[1]
    margin_x = max(int(width * 0.05), size)
    margin_y = max(int(height * 0.07), size)
    x = width - margin_x - tw - box[0]
    y = height - margin_y - th - box[1]
    pad = max(6, int(size * 0.35))
    d.rounded_rectangle([x + box[0] - pad, y + box[1] - pad,
                         x + box[0] + tw + pad, y + box[1] + th + pad],
                        radius=max(6, size // 4), fill=(0, 0, 0, 165))
    d.text((x, y), name, font=font, fill=(255, 255, 255, 245),
           direction="rtl", language="ar", stroke_width=2,
           stroke_fill=(0, 0, 0, 200))
    return im


if __name__ == "__main__":
    import sys
    print(stamp(sys.argv[1]))
