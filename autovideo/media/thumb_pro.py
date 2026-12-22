# -*- coding: utf-8 -*-
"""
صورة مصغرة احترافية (YouTube 1280x720 / Facebook 1200x630).
خلفية داكنة متوهجة + شخصية البومة + عنوان أصفر + جملة خضراء + شريط فيلم.

نقل حرفي من thumb_pro.py القديم بنفس الرسم بالظبط. الخط بيتنزّل مرة واحدة
لـ ~/.cache/thumb_fonts، ولو فيه خط عربي على الجهاز بيتستخدم من غير تنزيل.

الاستخدام:
    from autovideo.media.thumb_pro import make_thumbnail
    make_thumbnail(
        title="اختراع غيّر صوت العالم",   # السطر الأصفر الكبير
        hook="بالأدلة",                     # السطر الأخضر (كلمة/كلمتين)
        owl_path="assets/owl.png",          # صورة البومة الأصلية (يفضل PNG شفاف)
        frames=["scene1.jpg", "scene2.jpg", "scene3.jpg", "scene4.jpg"],
        badges=["معلومة", "قصة"],           # اختياري: كبسولتين فوق
        out_path="thumb_youtube.jpg",
        platform="youtube",                 # أو "facebook"
    )
"""
import os
import random
import urllib.request

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features

SIZES = {"youtube": (1280, 720), "facebook": (1200, 630)}

FONT_DIR = os.path.join(os.path.expanduser("~"), ".cache", "thumb_fonts")
FONT_URL = "https://github.com/google/fonts/raw/main/ofl/tajawal/Tajawal-{w}.ttf"
FONT_CANDIDATES = [
    os.path.join(FONT_DIR, "Tajawal-ExtraBold.ttf"),
    os.path.join(FONT_DIR, "Tajawal-Black.ttf"),
    "/system/fonts/NotoNaskhArabic-Bold.ttf",       # أندرويد/ترمكس
    "/system/fonts/NotoSansArabic-Bold.ttf",
    "/system/fonts/DroidNaskh-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

YELLOW = (255, 214, 10)
GREEN = (46, 230, 76)
CYAN = (40, 160, 255)
ORANGE = (255, 140, 30)
NAVY_TOP = (6, 12, 40)
NAVY_BOT = (14, 30, 80)


# ---------------------------------------------------------------- خطوط/عربي
def _find_font_path():
    import glob
    os.makedirs(FONT_DIR, exist_ok=True)
    target = FONT_CANDIDATES[0]
    if not os.path.exists(target):
        try:
            with urllib.request.urlopen(FONT_URL.format(w="ExtraBold"), timeout=15) as r:
                data = r.read()
            if len(data) > 20000:
                with open(target, "wb") as f:
                    f.write(data)
        except Exception:
            pass
    here = os.path.dirname(os.path.abspath(__file__))
    # خط المشروع: جذر المشروع (فوق مجلد الحزمة)، مش مسار ثابت ~/autovideo.
    project_root = os.path.dirname(os.path.dirname(here))
    cands = [target,
             os.path.join(project_root, "font.ttf"),
             ] + sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf")) \
               + [os.path.join(here, "fonts", "Amiri-Bold.ttf")] \
               + sorted(glob.glob("/system/fonts/*Arabic*.ttf")) \
               + FONT_CANDIDATES[1:]
    for p in cands:
        if os.path.exists(p):
            return p
    raise RuntimeError("مفيش خط عربي. نزّل Tajawal-ExtraBold.ttf في " + FONT_DIR)


_FONT_PATH = None
_RAQM = features.check("raqm")


def font(size):
    global _FONT_PATH
    if _FONT_PATH is None:
        _FONT_PATH = _find_font_path()
    if _RAQM:
        return ImageFont.truetype(_FONT_PATH, size, layout_engine=ImageFont.Layout.RAQM)
    return ImageFont.truetype(_FONT_PATH, size)


def ar(text):
    """تشكيل الحروف العربية: raqm لو موجود، وإلا arabic_reshaper + bidi."""
    if _RAQM:
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except ImportError:
        raise RuntimeError(
            "نزّل: pip install arabic-reshaper python-bidi  (مطلوبين لأن Pillow من غير raqm)"
        )


def _text_kwargs():
    return {"direction": "rtl", "language": "ar"} if _RAQM else {}


def _measure(draw, text, f):
    b = draw.textbbox((0, 0), ar(text), font=f, **_text_kwargs())
    return b[2] - b[0], b[3] - b[1], b


def fit_font(draw, text, max_w, max_h, start=200, min_size=40):
    s = start
    while s > min_size:
        f = font(s)
        w, h, _ = _measure(draw, text, f)
        if w <= max_w and h <= max_h:
            return f
        s -= 4
    return font(min_size)


# ---------------------------------------------------------------- عناصر الرسم
def gradient_bg(size):
    w, h = size
    img = Image.new("RGB", size)
    px = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        px.line([(0, y), (w, y)], fill=tuple(int(NAVY_TOP[i] + (NAVY_BOT[i] - NAVY_TOP[i]) * t) for i in range(3)))
    return img


def glow(base, box, color, radius=26, rounded=40, width=0, fill=None, alpha=210):
    """يرسم مستطيل مدوّر بتوهج نيون حواليه."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, rounded, outline=color + (alpha,), width=max(width, 10))
    layer = layer.filter(ImageFilter.GaussianBlur(radius))
    base.alpha_composite(layer)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle(box, rounded, fill=fill, outline=color if width else None, width=width)


def add_stars_and_light(base, seed=7):
    rnd = random.Random(seed)
    w, h = base.size
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(70):
        x, y, r = rnd.randint(0, w), rnd.randint(0, int(h * 0.6)), rnd.choice([1, 1, 2, 3])
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(90, 230)))
    # وهج خلف الشخصية
    glow_l = Image.new("RGBA", base.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_l)
    gd.ellipse([-int(w * .1), int(h * .05), int(w * .42), int(h * .95)], fill=(255, 150, 40, 120))
    gd.ellipse([int(w * .7), -int(h * .2), int(w * 1.1), int(h * .6)], fill=(40, 120, 255, 110))
    glow_l = glow_l.filter(ImageFilter.GaussianBlur(90))
    base.alpha_composite(glow_l)
    base.alpha_composite(layer)


def cutout_owl(path, target_h):
    """يحمّل صورة البومة. لو مفيهاش شفافية يشيل الخلفية المتصلة بالحواف (flood fill)."""
    img = Image.open(path).convert("RGBA")
    a = img.getchannel("A")
    if a.getextrema()[0] > 250:  # مفيش شفافية
        rgb = img.convert("RGB")
        w, h = rgb.size
        mask = Image.new("L", (w, h), 255)
        seeds = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1)]
        tmp = rgb.copy()
        for s in seeds:
            ImageDraw.floodfill(tmp, s, (255, 0, 255), thresh=38)
        key = Image.new("RGB", (w, h), (255, 0, 255))
        diff = ImageChops_diff_mask(tmp, key)
        mask = diff  # 255 = البومة، 0 = الخلفية
        mask = mask.filter(ImageFilter.GaussianBlur(1.2))
        img.putalpha(mask)
    bbox = img.getchannel("A").getbbox()
    if bbox:
        img = img.crop(bbox)
    r = target_h / img.height
    return img.resize((int(img.width * r), target_h), Image.LANCZOS)


def ImageChops_diff_mask(a, b):
    from PIL import ImageChops
    d = ImageChops.difference(a, b).convert("L")
    return d.point(lambda v: 0 if v < 8 else 255)  # 0 = مفلّد (خلفية)


def paste_with_glow(base, sprite, xy, color=(255, 170, 60), radius=18):
    sh = Image.new("RGBA", base.size, (0, 0, 0, 0))
    a = sprite.getchannel("A").filter(ImageFilter.MaxFilter(9))
    halo = Image.new("RGBA", sprite.size, color + (255,))
    halo.putalpha(a.point(lambda v: int(v * 0.55)))
    sh.paste(halo, xy, halo)
    sh = sh.filter(ImageFilter.GaussianBlur(radius))
    base.alpha_composite(sh)
    base.alpha_composite(sprite, xy)


def text_outlined(base, center, text, f, fill, stroke=(10, 10, 10), stroke_w=8, shadow=True):
    d = ImageDraw.Draw(base)
    cx, cy = center
    shaped = ar(text)
    kw = _text_kwargs()
    if shadow:
        d.text((cx + 5, cy + 7), shaped, font=f, fill=(0, 0, 0, 200), anchor="mm",
               stroke_width=stroke_w, stroke_fill=(0, 0, 0, 200), **kw)
    d.text((cx, cy), shaped, font=f, fill=fill, anchor="mm", stroke_width=stroke_w,
           stroke_fill=stroke, **kw)


def badge(base, center, text, color, h=64):
    d = ImageDraw.Draw(base)
    f = font(int(h * 0.62))
    tw, _, _ = _measure(d, text, f)
    w = tw + 80
    cx, cy = center
    box = (cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2)
    glow(base, box, color, radius=14, rounded=h // 2, width=4, fill=(10, 14, 36, 235), alpha=230)
    d = ImageDraw.Draw(base)
    d.text((cx, cy - 2), ar(text), font=f, fill=(255, 255, 255), anchor="mm", **_text_kwargs())


def film_strip(base, box, frames):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(base)
    # الشريط
    glow(base, box, CYAN, radius=20, rounded=26, width=0, fill=(8, 10, 22, 255), alpha=220)
    d = ImageDraw.Draw(base)
    hole_w, hole_h, gap = 26, 14, 20
    for yy in (y0 + 8, y1 - 8 - hole_h):
        x = x0 + 18
        while x + hole_w < x1 - 14:
            d.rounded_rectangle((x, yy, x + hole_w, yy + hole_h), 4, fill=(235, 240, 255))
            x += hole_w + gap
    # الكادرات
    n = max(len(frames), 1)
    pad = 26
    inner_y0, inner_y1 = y0 + 8 + 14 + 10, y1 - 8 - 14 - 10
    fw = (x1 - x0 - pad * 2 - (n - 1) * 14) // n
    for i, fp in enumerate(frames):
        try:
            im = Image.open(fp).convert("RGB")
        except Exception:
            im = Image.new("RGB", (fw, inner_y1 - inner_y0), (30, 40, 70))
        im = ImageOps.fit(im, (fw, inner_y1 - inner_y0), Image.LANCZOS)
        fx = x0 + pad + i * (fw + 14)
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width, im.height), 12, fill=255)
        base.paste(im, (fx, inner_y0), mask)
        ImageDraw.Draw(base).rounded_rectangle((fx, inner_y0, fx + fw, inner_y1), 12, outline=(255, 255, 255), width=3)




def owl_panel(scene_path, panel_h, s):
    """يقص منطقة البومة (وسط صورة thumb_bg) ويعملها بانل بحواف متلاشية."""
    im = Image.open(scene_path).convert("RGB")
    W0, H0 = im.size
    cw = int(W0 * 0.58)
    x0 = max(0, (W0 - cw) // 2)
    im = im.crop((x0, 0, x0 + cw, H0))
    from PIL import ImageEnhance
    im = ImageEnhance.Contrast(im).enhance(1.12)
    im = ImageEnhance.Color(im).enhance(1.2)
    pw = int(panel_h * im.width / im.height)
    im = im.resize((pw, panel_h), Image.LANCZOS).convert("RGBA")
    mh = Image.new("L", (pw, panel_h), 255)
    dh = ImageDraw.Draw(mh)
    start = pw * 0.55
    for x in range(pw):
        a = 255 if x < start else int(255 * max(0.0, 1 - (x - start) / (pw - start)) ** 1.4)
        dh.line([(x, 0), (x, panel_h)], fill=a)
    mv = Image.new("L", (pw, panel_h), 255)
    dv = ImageDraw.Draw(mv)
    for y in range(panel_h):
        a = 255
        if y < panel_h * 0.06:
            a = int(255 * y / (panel_h * 0.06))
        elif y > panel_h * 0.90:
            a = int(255 * max(0.0, 1 - (y - panel_h * 0.90) / (panel_h * 0.10)))
        dv.line([(0, y), (pw, y)], fill=a)
    from PIL import ImageChops
    im.putalpha(ImageChops.multiply(mh, mv))
    return im


def _fit_lines(d, lines, max_w, max_h, start, min_size):
    size = start
    while size >= min_size:
        f = font(size)
        lh = int(size * 1.12)
        if all(_measure(d, ln, f)[0] <= max_w for ln in lines) and lh * len(lines) <= max_h:
            return f, lh
        size -= 4
    return None, None


def title_in_box(base, box, text, fill, s):
    d = ImageDraw.Draw(base)
    x0, y0, x1, y1 = box
    mw, mh = (x1 - x0) - int(60 * s), (y1 - y0) - int(24 * s)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    words = text.split()
    f, lh = _fit_lines(d, [text], mw, mh, int(230 * s), int(130 * s))
    lines = [text]
    if f is None and len(words) > 1:
        best = None
        for k in range(1, len(words)):
            a, b = " ".join(words[:k]), " ".join(words[k:])
            diff = abs(len(a) - len(b))
            if best is None or diff < best[0]:
                best = (diff, [a, b])
        lines = best[1]
        f, lh = _fit_lines(d, lines, mw, mh, int(200 * s), int(48 * s))
    if f is None:
        f, lh = font(int(48 * s)), int(54 * s)
    n = len(lines)
    for i, ln in enumerate(lines):
        y = cy + int((i - (n - 1) / 2) * lh)
        text_outlined(base, (cx, y), ln, f, fill, stroke=(255, 255, 255), stroke_w=0, shadow=False)


# ---------------------------------------------------------------- الدالة الرئيسية
def make_thumbnail(title, hook, owl_path, out_path, frames=None, badges=None, platform="youtube",
                   bg_path=None, owl_scene=None):
    """
    title : السطر الأصفر (حتى ~25 حرف مثالي)
    hook  : السطر الأخضر (كلمة/كلمتين)
    frames: قائمة صور (لقطات من الفيديو) تتحط في شريط الفيلم؛ لو فاضية الشريط مش بيظهر.
    bg_path: خلفية اختيارية (صورة مشهد) بتتغمق وتتغطى بالتدرج.
    owl_scene: صورة مولّدة فيها البومة في النص (thumb_bg.jpg): بتتقص وتتحط بانل على اليسار.
    """
    W, H = SIZES.get(platform, SIZES["youtube"])
    s = W / 1280.0  # مقياس نسبي
    base = gradient_bg((W, H)).convert("RGBA")

    if bg_path and os.path.exists(bg_path):
        bg = ImageOps.fit(Image.open(bg_path).convert("RGB"), (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(4))
        dark = Image.new("RGB", (W, H), (6, 12, 40))
        base = Image.blend(bg, dark, 0.72).convert("RGBA")

    add_stars_and_light(base)

    has_strip = bool(frames)
    strip_h = int(190 * s) if has_strip else 0
    strip_box = (int(30 * s), H - strip_h - int(24 * s), W - int(30 * s), H - int(24 * s))
    top_zone_bottom = strip_box[1] - int(10 * s) if has_strip else H - int(20 * s)

    # --- البومة (يسار) ---
    if owl_scene and os.path.exists(owl_scene):
        owl = owl_panel(owl_scene, int(top_zone_bottom - 6 * s), s)
        owl_xy = (0, top_zone_bottom - owl.height)
        base.alpha_composite(owl, owl_xy)
        owl_w, fade = owl.width, int(owl.width * 0.30)
    elif owl_path and os.path.exists(owl_path):
        owl_h = int((top_zone_bottom - 10 * s) * 1.0)
        owl = cutout_owl(owl_path, owl_h)
        owl_xy = (int(10 * s), top_zone_bottom - owl.height)
        paste_with_glow(base, owl, owl_xy)
        owl_w, fade = owl.width, int(30 * s)
    else:  # من غير صورة: النص ياخد العرض كله
        owl_xy, owl_w, fade = (0, 0), 0, 0

    # --- منطقة النص (يمين البومة) ---
    tx0 = owl_xy[0] + owl_w - fade
    tx0 = max(tx0, int(W * 0.30)) if owl_w else int(40 * s)
    tx1 = W - int(40 * s)
    cx = (tx0 + tx1) // 2

    # كبسولات علوية
    y_cursor = int(26 * s)
    if badges:
        bw = (tx1 - tx0) // len(badges)
        cols = [ORANGE, CYAN, GREEN]
        for i, b in enumerate(badges[:3]):
            badge(base, (tx0 + bw * i + bw // 2, y_cursor + int(34 * s)), b, cols[i % 3], h=int(66 * s))
        y_cursor += int(100 * s)

    avail = top_zone_bottom - y_cursor
    yellow_h = int(avail * 0.52)
    green_h = int(avail * 0.34)
    gap = avail - yellow_h - green_h

    d = ImageDraw.Draw(base)

    # الصندوق الأصفر - العنوان
    yb = (tx0, y_cursor, tx1, y_cursor + yellow_h)
    glow(base, yb, YELLOW, radius=22, rounded=int(48 * s), width=0, fill=YELLOW + (255,))
    d = ImageDraw.Draw(base)
    # تدرج لمعة خفيفة
    shine = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(shine).rounded_rectangle((yb[0] + 8, yb[1] + 8, yb[2] - 8, yb[1] + yellow_h // 2),
                                            int(40 * s), fill=(255, 255, 255, 55))
    base.alpha_composite(shine)
    title_in_box(base, yb, title, (12, 12, 12), s)

    # الصندوق الأخضر - الجملة
    gw = int((tx1 - tx0) * 0.72)
    gx0 = cx - gw // 2
    gb = (gx0, y_cursor + yellow_h + gap, gx0 + gw, y_cursor + yellow_h + gap + green_h)
    glow(base, gb, GREEN, radius=24, rounded=int(44 * s), width=6, fill=(14, 150, 40, 255), alpha=240)
    d = ImageDraw.Draw(base)
    fg = fit_font(d, hook, gw - int(50 * s), int(green_h * 0.60), start=min(int(200 * s), int(green_h * 0.70)))
    text_outlined(base, (cx, gb[1] + green_h // 2), hook, fg, (255, 255, 255), stroke=(5, 70, 20), stroke_w=int(7 * s))

    # شريط الفيلم
    if has_strip:
        film_strip(base, strip_box, frames[:4])

    out = base.convert("RGB")
    if platform == "youtube" or out_path.lower().endswith((".jpg", ".jpeg")):
        out.save(out_path, quality=92, optimize=True)
    else:
        out.save(out_path)
    return out_path


# ---------------------------------------------------------------- صورة مولّدة + عنوان بالكود
def _balanced_lines(words, n):
    total = sum(len(w) for w in words) + len(words) - 1
    target = total / n
    lines, cur = [], []
    for w in words:
        if cur and len(" ".join(cur + [w])) > target * 1.15 and len(lines) < n - 1:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    lines.append(" ".join(cur))
    return lines


def art_thumbnail(art_path, title, out_path, platform="youtube"):
    """صورة مولّدة (بومة + عنصر + خلفية) + عنوان عربي أصفر بحد أسود وتوهج أبيض فوق."""
    W, H = SIZES.get(platform, SIZES["youtube"])
    s = W / 1280.0
    img = ImageOps.fit(Image.open(art_path).convert("RGB"), (W, H), Image.LANCZOS).convert("RGBA")

    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    th = int(H * 0.45)
    for y in range(th):
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, int(120 * (1 - y / th) ** 1.5)))
    img.alpha_composite(shade)

    d = ImageDraw.Draw(img)
    words = title.split()
    box_w, box_h = int(W * 0.78), int(H * 0.34)
    best = None
    for n in (1, 2, 3):
        if n > len(words):
            break
        lines = _balanced_lines(words, n)
        f, lh = _fit_lines(d, lines, box_w, box_h, int(150 * s), int(40 * s))
        if f is None:
            continue
        if best is None or f.size > best[0] * 1.12:
            best = (f.size, lines, f, lh)
    if best is None:
        f = font(int(44 * s))
        best = (f.size, [title], f, int(50 * s))
    _, lines, f, lh = best

    sw = max(4, int(f.size * 0.10))
    cx = W // 2
    top = int(H * 0.035)
    kw = _text_kwargs()
    for i, ln in enumerate(lines):
        y = top + int(lh * (i + 0.5))
        shaped = ar(ln)
        d.text((cx + 4, y + 7), shaped, font=f, fill=(0, 0, 0, 170), anchor="mm",
               stroke_width=sw + 4, stroke_fill=(0, 0, 0, 170), **kw)
        d.text((cx, y), shaped, font=f, fill=(255, 255, 255), anchor="mm",
               stroke_width=sw + int(6 * s), stroke_fill=(255, 255, 255), **kw)
        d.text((cx, y), shaped, font=f, fill=(0, 0, 0), anchor="mm",
               stroke_width=sw, stroke_fill=(0, 0, 0), **kw)
        d.text((cx, y), shaped, font=f, fill=YELLOW, anchor="mm", **kw)

    img.convert("RGB").save(out_path, quality=92, optimize=True)
    return out_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 5:
        print("usage: python thumb_pro.py 'العنوان' 'الجملة' owl.png out.jpg [frame1 frame2 ...]")
        sys.exit(1)
    make_thumbnail(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], frames=sys.argv[5:] or None,
                   badges=None, platform="youtube")
    make_thumbnail(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].replace(".jpg", "_fb.jpg"),
                   frames=sys.argv[5:] or None, platform="facebook")
    print("done")
