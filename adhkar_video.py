#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ريلز أذكار: صورة إسلامية ثابتة هادية + صوت الذكر (عمودي 1080x1920)
  python adhkar_video.py --list          ← التصنيفات وأرقامها
  python adhkar_video.py 1               ← فيديو لتصنيف رقم 1 (أو جزء من الاسم)
  python adhkar_video.py 1 --max 60      ← أقصى مدة بالثواني (الافتراضي 90)
الناتج: adhkar_out/adhkar_<رقم>.mp4 (+ الصورة .png). مش بينشر."""
import json, math, os, subprocess, sys, urllib.request, tempfile

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "adhkar_raw_1.json")
OUT = os.path.join(BASE, "adhkar_out")
RUNS = os.path.join(OUT, "runs")
FONTS = os.path.join(BASE, "fonts")
AUDIO_BASE = "https://raw.githubusercontent.com/rn0x/Adhkar-json/main"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/amiri/%s"
W, H = 1080, 1920


def get_font(name):
    os.makedirs(FONTS, exist_ok=True)
    p = os.path.join(FONTS, name)
    if not os.path.exists(p) or os.path.getsize(p) < 50000:
        req = urllib.request.Request(FONT_URL % name, headers={"User-Agent": "Mozilla/5.0"})
        open(p, "wb").write(urllib.request.urlopen(req, timeout=60).read())
    return p


def raqm():
    try:
        from PIL import features
        return features.check("raqm")
    except Exception:
        return False


RAQM = raqm()


def prep(t):
    """لو PIL فيه raqm بيتولى التشكيل والاتجاه بنفسه، غير كده بنعمله يدوي"""
    if RAQM:
        return t
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(t))


def kw():
    return {"direction": "rtl", "language": "ar"} if RAQM else {}


def tw(font, t):
    return font.getlength(prep(t), **kw())


def wrap(font, text, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and tw(font, t) > maxw:
            lines.append(cur); cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def star(cx, cy, r, n=8):
    pts = []
    for i in range(n * 2):
        a = math.pi * i / n - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.62
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def make_image(title, path):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):  # تدرّج هادي أخضر مزرق
        k = y / H
        d.line([(0, y), (W, y)], fill=(int(10 + 8 * k), int(58 - 22 * k), int(62 - 16 * k)))
    # زخرفة نجوم خفيفة جدًا
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    step = 180
    for row, y in enumerate(range(-step // 2, H + step, step)):
        for x in range(-step // 2 + (step // 2 if row % 2 else 0), W + step, step):
            od.polygon(star(x, y, 62), outline=(255, 255, 255, 22), width=2)
            od.ellipse([x - 10, y - 10, x + 10, y + 10], outline=(212, 175, 55, 26), width=2)
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)
    gold = (214, 178, 84)
    d.rounded_rectangle([50, 50, W - 50, H - 50], 44, outline=gold, width=5)
    d.rounded_rectangle([76, 76, W - 76, H - 76], 34, outline=(214, 178, 84, 120), width=2)
    # هلال ونجمة في القمة
    d.ellipse([W // 2 - 70, 190, W // 2 + 70, 330], fill=gold)
    d.ellipse([W // 2 - 40, 178, W // 2 + 100, 318], fill=(14, 52, 56))
    d.polygon(star(W // 2 + 62, 258, 26, 5), fill=gold)
    bold = get_font("Amiri-Bold.ttf")
    reg = get_font("Amiri-Regular.ttf")
    d.text((W // 2, 470), prep("بسم الله الرحمن الرحيم"), font=ImageFont.truetype(reg, 52),
           fill=(190, 215, 205), anchor="mm", **kw())
    size = 132
    while True:
        f = ImageFont.truetype(bold, size)
        lines = wrap(f, title, W - 260)
        if len(lines) <= 3 or size <= 70:
            break
        size -= 6
    lh = int(size * 1.55)
    y0 = H // 2 + 40 - (len(lines) - 1) * lh // 2
    for i, ln in enumerate(lines):
        d.text((W // 2, y0 + i * lh), prep(ln), font=f, fill=(255, 250, 235), anchor="mm", **kw())
    # فاصل ذهبي
    yl = y0 + (len(lines) - 1) * lh // 2 + int(size * 1.1)
    d.line([(W // 2 - 190, yl), (W // 2 + 190, yl)], fill=gold, width=4)
    d.polygon(star(W // 2, yl, 20), fill=gold)
    d.text((W // 2, H - 220), prep("استمع بقلبك"), font=ImageFont.truetype(reg, 50),
           fill=(190, 215, 205), anchor="mm", **kw())
    img.save(path)


def main():
    d = json.load(open(RAW, encoding="utf-8"))
    args = [a for a in sys.argv[1:]]
    if not args or args[0] == "--list":
        for i, x in enumerate(d):
            print(i, "-", x["category"])
        return
    mx = 90.0
    if "--max" in args:
        i = args.index("--max"); mx = float(args[i + 1]); del args[i:i + 2]
    a = args[0]
    if a.isdigit():
        n = int(a); cat = d[n]
    else:
        m = [(i, x) for i, x in enumerate(d) if a in x["category"]]
        if not m:
            print("مفيش تصنيف بالاسم ده"); sys.exit(1)
        n, cat = m[0]
    os.makedirs(RUNS, exist_ok=True)
    run_dir = tempfile.mkdtemp(prefix="adhkar_%d_" % n, dir=RUNS)
    png = os.path.join(run_dir, "adhkar_%d.png" % n)
    mp3 = os.path.join(run_dir, "adhkar_%d.mp3" % n)
    out = os.path.join(run_dir, "adhkar_%d.mp4" % n)
    print("التصنيف:", cat["category"])
    make_image(cat["category"], png)
    req = urllib.request.Request(AUDIO_BASE + cat["audio"], headers={"User-Agent": "Mozilla/5.0"})
    open(mp3, "wb").write(urllib.request.urlopen(req, timeout=90).read())
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "default=nw=1:nk=1", mp3]).decode().strip())
    t = min(dur, mx)
    af = "afade=t=out:st=%.1f:d=2" % max(0, t - 2) if dur > mx else "anull"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "2", "-i", png,
                    "-i", mp3, "-t", "%.1f" % t, "-af", af, "-vf", "format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", out], check=True)
    print("OUT:", out, "| المدة %d ثانية (الصوت الأصلي %d)" % (int(t), int(dur)))


if __name__ == "__main__":
    main()
