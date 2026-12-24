import os, json
from PIL import Image, ImageDraw, ImageFont
BASE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(BASE, "fonts", "Amiri-Bold.ttf")

def _name():
    try:
        c = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
        n = c.get("brand_name") or "حكايات النور"
        return "حكايات النور" if "تعلم واكتشف" in str(n) else n
    except Exception:
        return "حكايات النور"

def stamp(path, name=None):
    name = name or _name()
    if "تعلم واكتشف" in str(name):
        raise ValueError("الاسم القديم ظهر - النشر موقوف")
    im = Image.open(path).convert("RGBA")
    W, H = im.size
    size = max(30, int(W * 0.04))
    f = ImageFont.truetype(FONT, size)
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
