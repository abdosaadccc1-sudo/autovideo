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


if __name__ == "__main__":
    import sys
    print(stamp(sys.argv[1]))
