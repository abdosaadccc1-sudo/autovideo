#!/usr/bin/env python3
"""حكايات النور — carousel builder.

Square 1080x1080 slides and vertical 1080x1920 versions of the same design:
photographic night background, single warm light, thin gold frame, Amiri
title in gold, white body text with tashkeel, source line, watermark.

  python3 carousel.py --job jobs.json          # [{kind,bg,out,kicker,title,text,sub,source,note,page,glow}]
  python3 carousel.py --selftest
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageEnhance

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(os.path.dirname(HERE))
FONTS = os.path.join(BASE, "fonts")
BGS = os.path.join(BASE, "adhkar_bgs")

GOLD = (224, 190, 128)
GOLD_DIM = (206, 170, 110)
WHITE = (250, 247, 241)
CREAM = (240, 226, 199)
INK = (9, 14, 24)

SIZES = {"sq": (1080, 1080), "vt": (1080, 1920)}


# ------------------------------------------------------------------ fonts
def _bg_path(path):
    """مسار الخلفية: من الريبو لو نسبي، وإلا أول صورة ليلية في adhkar_bgs."""
    if os.path.isabs(path) and os.path.isfile(path):
        return path
    cand = os.path.join(BGS, os.path.basename(str(path)))
    if os.path.isfile(cand):
        return cand
    if os.path.isfile(str(path)):
        return str(path)
    for name in sorted(os.listdir(BGS)):
        if name.lower().endswith((".jpg", ".jpeg", ".png")):
            return os.path.join(BGS, name)
    raise SystemExit("مفيش خلفية متاحة في adhkar_bgs")


def font(name, size):
    path = os.path.join(FONTS, name)
    f = ImageFont.truetype(path, size)
    return f


def cairo(size, weight="SemiBold"):
    """خط الواجهة: Cairo لو موجود، وإلا Amiri (نفس الشكل المقبول)."""
    for name in ("Cairo-VF.ttf", "Cairo-Regular.ttf"):
        path = os.path.join(FONTS, name)
        if os.path.isfile(path):
            f = ImageFont.truetype(path, size)
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
            return f
    fallback = "Amiri-Regular.ttf" if str(weight).lower() in ("light", "regular") else "Amiri-Bold.ttf"
    return ImageFont.truetype(os.path.join(FONTS, fallback), size)


# ------------------------------------------------------------- background
def load_bg(path, size, sharp=True, crop_bottom=0.07):
    W, H = size
    im = Image.open(_bg_path(path)).convert("RGB")
    if crop_bottom:
        w0, h0 = im.size
        im = im.crop((0, 0, w0, int(h0 * (1 - crop_bottom))))
    sw, sh = im.size
    target = W / H
    if sw / sh > target:
        nw = int(sh * target)
        im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / target)
        top = int((sh - nh) * 0.35)
        im = im.crop((0, top, sw, top + nh))
    im = im.resize((W, H), Image.LANCZOS)
    if sharp:
        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=110, threshold=2))
        im = ImageEnhance.Sharpness(im).enhance(1.2)
    return im.convert("RGBA")


def load_bg_extend(path, size, crop_bottom=0.07):
    """Square/tall photo placed centred; top and bottom filled with a blurred,
    darkened enlargement so the vertical frame stays sharp where it matters."""
    W, H = size
    im = Image.open(_bg_path(path)).convert("RGB")
    if crop_bottom:
        w0, h0 = im.size
        im = im.crop((0, 0, w0, int(h0 * (1 - crop_bottom))))
    # backdrop: fill the frame with a blurred cover-crop
    bw, bh = im.size
    scale = max(W / bw, H / bh)
    back = im.resize((int(bw * scale) + 1, int(bh * scale) + 1), Image.LANCZOS)
    bx = (back.size[0] - W) // 2
    by = (back.size[1] - H) // 2
    back = back.crop((bx, by, bx + W, by + H)).filter(ImageFilter.GaussianBlur(26))
    back = ImageEnhance.Brightness(back).enhance(0.55)
    # sharp plate: full width, keep aspect
    pw = W
    ph = int(bh * (pw / bw))
    plate = im.resize((pw, ph), Image.LANCZOS)
    plate = plate.filter(ImageFilter.UnsharpMask(radius=1.6, percent=110, threshold=2))
    plate = ImageEnhance.Sharpness(plate).enhance(1.2)
    top = int((H - ph) * 0.42)
    canvas = back.convert("RGBA")
    # soften the seam
    mask = Image.new("L", (pw, ph), 255)
    m = 26
    grad = Image.new("L", (1, m))
    for i in range(m):
        grad.putpixel((0, i), int(255 * i / m))
    mask.paste(grad.resize((pw, m)), (0, 0))
    mask.paste(grad.resize((pw, m)).transpose(Image.FLIP_TOP_BOTTOM), (0, ph - m))
    canvas.paste(plate.convert("RGBA"), (0, top), mask)
    return canvas


def load_bg_photo_top(path, size, crop_bottom=0.07, photo_h=1080, fade_from=470, fade_to=920):
    """Full-width sharp photo across the top, fading into deep night for the text area."""
    W, H = size
    im = Image.open(_bg_path(path)).convert("RGB")
    if crop_bottom:
        w0, h0 = im.size
        im = im.crop((0, 0, w0, int(h0 * (1 - crop_bottom))))
    bw, bh = im.size
    ph = int(bh * (W / bw))
    plate = im.resize((W, ph), Image.LANCZOS)
    plate = plate.filter(ImageFilter.UnsharpMask(radius=1.6, percent=115, threshold=2))
    plate = ImageEnhance.Sharpness(plate).enhance(1.25)
    canvas = Image.new("RGBA", (W, H), (6, 10, 18, 255))
    canvas.paste(plate.convert("RGBA"), (0, 0))
    # fade the photo into the dark field
    g = Image.new("L", (1, fade_to - fade_from))
    for i in range(fade_to - fade_from):
        t = i / max(1, fade_to - fade_from - 1)
        g.putpixel((0, i), int(255 * (t ** 1.5)))
    fade = Image.new("RGBA", (W, fade_to - fade_from), (6, 10, 18))
    fade.putalpha(g.resize((W, fade_to - fade_from)))
    canvas.alpha_composite(fade, (0, fade_from))
    ImageDraw.Draw(canvas).rectangle([0, fade_to, W, H], fill=(6, 10, 18, 255))
    return canvas


def radial(size, center, radius, color, alpha_max):
    W, H = size
    layer = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(layer)
    steps = 26
    for i in range(steps, 0, -1):
        r = int(radius * i / steps)
        a = int(alpha_max * (1 - i / steps) ** 1.5)
        d.ellipse([center[0] - r, center[1] - r, center[0] + r, center[1] + r], fill=a)
    layer = layer.filter(ImageFilter.GaussianBlur(radius // 3))
    out = Image.new("RGBA", (W, H), color)
    out.putalpha(layer)
    return out


def vgrad(size, a_top, a_bottom, color=INK):
    W, H = size
    g = Image.new("L", (1, H))
    for y in range(H):
        t = y / max(1, H - 1)
        g.putpixel((0, y), int(a_top + (a_bottom - a_top) * t))
    layer = Image.new("RGBA", (W, H), color)
    layer.putalpha(g.resize((W, H)))
    return layer


def vignette(size, strength=120):
    W, H = size
    small = Image.new("L", (64, 64), 0)
    d = ImageDraw.Draw(small)
    for i in range(24, 0, -1):
        r = 32 * i / 24
        d.ellipse([32 - r, 32 - r, 32 + r, 32 + r], fill=int(strength * (1 - i / 24) ** 1.2))
    small = small.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BICUBIC)
    layer = Image.new("RGBA", (W, H), (2, 5, 11))
    layer.putalpha(small)
    return layer


def grade(im, glow=None, dark=48, warm=True):
    W, H = im.size
    out = im.copy()
    out = Image.alpha_composite(out, Image.new("RGBA", (W, H), (10, 16, 30, dark)))
    if warm:
        out = Image.alpha_composite(out, Image.new("RGBA", (W, H), (46, 24, 6, 26)))
    if glow:
        gx, gy, gr, ga = glow
        out = Image.alpha_composite(out, radial((W, H), (gx, gy), gr, (255, 176, 96), ga))
    out = Image.alpha_composite(out, vignette((W, H), 135))
    return out


# ------------------------------------------------------------------ text
def wrap(text, f, maxw):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if f.getlength(t, direction="rtl", language="ar") <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def fit(text, fname, maxw, maxh, start, floor, lh=1.62, weight=None):
    size = start
    while size > floor:
        f = cairo(size, weight) if fname == "cairo" else font(fname, size)
        lines = wrap(text, f, maxw)
        if len(lines) * size * lh <= maxh:
            return f, lines, size, lh
        size -= 2
    f = cairo(floor, weight) if fname == "cairo" else font(fname, floor)
    return f, wrap(text, f, maxw), floor, lh


def glow_text(canvas, xy, text, f, fill, anchor="ma", glow=(0, 0, 0, 200), radius=16):
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=f, fill=glow, anchor=anchor,
                               direction="rtl", language="ar")
    canvas.alpha_composite(layer.filter(ImageFilter.GaussianBlur(radius)))
    ImageDraw.Draw(canvas).text(xy, text, font=f, fill=fill, anchor=anchor,
                                direction="rtl", language="ar")


def block_height(lines, size, lh):
    return int(len(lines) * size * lh)


def draw_block(canvas, lines, f, size, lh, top, color, glow_radius=10):
    y = top
    for line in lines:
        glow_text(canvas, (canvas.size[0] // 2, y), line, f, color, radius=glow_radius)
        y += int(size * lh)
    return y


def ornament(canvas, cx, y, half=120, color=GOLD, alpha=200, diamond=9):
    d = ImageDraw.Draw(canvas)
    d.line([cx - half, y, cx - diamond * 2, y], fill=(*color, alpha), width=1)
    d.line([cx + diamond * 2, y, cx + half, y], fill=(*color, alpha), width=1)
    d.polygon([(cx, y - diamond), (cx + diamond, y), (cx, y + diamond), (cx - diamond, y)],
              outline=(*color, min(255, alpha + 30)), width=2)
    d.ellipse([cx - 3, y - 3, cx + 3, y + 3], fill=(*color, alpha))


def frame(canvas, box, radius, fill_alpha=46):
    x0, y0, x1, y1 = box
    if fill_alpha:
        ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).rounded_rectangle(box, radius=radius, fill=(8, 13, 22, fill_alpha))
        canvas.alpha_composite(ov)
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle(box, radius=radius, outline=(*GOLD, 215), width=3)
    d.rounded_rectangle([x0 + 12, y0 + 12, x1 - 12, y1 - 12], radius=max(6, radius - 10),
                        outline=(*GOLD, 70), width=1)
    for cx, cy in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]:
        d.polygon([(cx, cy - 7), (cx + 7, cy), (cx, cy + 7), (cx - 7, cy)],
                  fill=(*GOLD, 235))


def watermark_row(canvas, y, text="حكايات النور", size=30):
    W = canvas.size[0]
    f = cairo(size, "Light")
    tw = f.getlength(text, direction="rtl", language="ar")
    d = ImageDraw.Draw(canvas)
    glow_text(canvas, (W // 2, y), text, f, (*GOLD, 210), radius=12)
    d = ImageDraw.Draw(canvas)
    gap = tw / 2 + 26
    d.line([W // 2 - gap - 70, y + size // 2, W // 2 - gap, y + size // 2], fill=(*GOLD, 90), width=1)
    d.line([W // 2 + gap, y + size // 2, W // 2 + gap + 70, y + size // 2], fill=(*GOLD, 90), width=1)


def grain(canvas, amount=6):
    import random
    W, H = canvas.size
    noise = Image.effect_noise((W, H), amount).convert("L").point(lambda v: 128 + (v - 128) // 3)
    layer = Image.merge("RGBA", (noise, noise, noise, Image.new("L", (W, H), 12)))
    return Image.alpha_composite(canvas, layer)


# ------------------------------------------------------------------ slides
def build(job):
    kind = job.get("kind", "sq")
    W, H = SIZES[kind]
    if kind == "vt":
        canvas = load_bg_photo_top(job["bg"], (W, H))
    else:
        canvas = load_bg(job["bg"], (W, H))
    canvas = grade(canvas, glow=job.get("glow"), dark=job.get("dark", 48))

    if kind == "sq":
        box = (44, 44, W - 44, H - 108)
        radius = 28
        kicker_y, title_top = 92, 168
        title_max_w = W - 200
        title_size, title_floor = 88, 60
        body_max_w = W - 210
        source_y = box[3] - 66
        wm_y = H - 62
    else:
        box = (60, 60, W - 60, H - 150)
        radius = 34
        kicker_y, title_top = (1016 if job.get("text") else 1052), 1092
        title_max_w = W - 230
        title_size, title_floor = 96, 64
        body_max_w = W - 250
        source_y = 1734
        wm_y = H - 90

    frame(canvas, box, radius, fill_alpha=46 if kind == "sq" else 18)
    if kind == "sq":
        scrim = vgrad((W, H), 0, 120, (4, 7, 13)).crop((0, int(H * 0.52), W, H))
        canvas.alpha_composite(scrim, (0, int(H * 0.52)))
    cx = W // 2

    if job.get("kicker"):
        kf = cairo(30 if kind == "sq" else 34, "SemiBold")
        glow_text(canvas, (cx, kicker_y), job["kicker"], kf, (*CREAM, 225), radius=10)

    # title
    if not job.get("text"):
        title_top = (kicker_y + 70) if kind == "vt" else box[1] + int((box[3] - box[1]) * 0.26)
    tf = font("Amiri-Bold.ttf", title_size)
    tlines = wrap(job["title"], tf, title_max_w)
    while len(tlines) > 2 and title_size > title_floor:
        title_size -= 4
        tf = font("Amiri-Bold.ttf", title_size)
        tlines = wrap(job["title"], tf, title_max_w)
    y = title_top + (0 if kind == "sq" else 20)
    asc, desc = tf.getmetrics()
    for line in tlines:
        glow_text(canvas, (cx, y), line, tf, GOLD, radius=20)
        y += int((asc + desc) * 1.06)
    title_bottom = y - int(desc * 0.55)

    orn_y = title_bottom + (52 if kind == "sq" else 66)
    ornament(canvas, cx, orn_y, half=140 if kind == "sq" else 170)

    if not job.get("text"):
        # cover: subtitle under the ornament, optional pill near the frame bottom
        if job.get("sub"):
            sf, slines, ssize, slh = fit(job["sub"], "Amiri-Regular.ttf", body_max_w, 400,
                                         start=52 if kind == "sq" else 62, floor=38, lh=1.8)
            y = orn_y + (70 if kind == "sq" else 46)
            draw_block(canvas, slines, sf, ssize, slh, y, CREAM, glow_radius=10)
        if job.get("pill"):
            pf = cairo(30 if kind == "sq" else 34, "SemiBold")
            tw = pf.getlength(job["pill"], direction="rtl", language="ar")
            pw, ph = int(tw + 84), (66 if kind == "sq" else 76)
            px, py = (W - pw) // 2, box[3] - (150 if kind == "sq" else 120)
            ImageDraw.Draw(canvas).rounded_rectangle([px, py, px + pw, py + ph], radius=ph // 2,
                                                     fill=(*CREAM, 236))
            ImageDraw.Draw(canvas).text((W // 2, py + ph // 2 - 2), job["pill"], font=pf,
                                        fill=(38, 32, 26), anchor="mm",
                                        direction="rtl", language="ar")
        band = vgrad((W, H), 0, 175, (4, 7, 13)).crop((0, wm_y - 34, W, H))
        canvas.alpha_composite(band, (0, wm_y - 34))
        watermark_row(canvas, wm_y, size=30 if kind == "sq" else 34)
        if job.get("page"):
            pf = cairo(24 if kind == "sq" else 28, "SemiBold")
            ImageDraw.Draw(canvas).text((box[0] + 26, box[3] - 54), job["page"], font=pf,
                                        fill=(*GOLD, 170), anchor="la", direction="rtl", language="ar")
        canvas = grain(canvas)
        os.makedirs(os.path.dirname(job["out"]), exist_ok=True)
        canvas.convert("RGB").save(job["out"], quality=95, subsampling=1)
        return job["out"]

    # body (+ optional reward line) and source, laid out bottom-up inside the frame
    MARGIN = 40
    inner_bottom = box[3] - MARGIN
    src_size = 25 if kind == "sq" else 29
    src_f = cairo(src_size, "Light")
    src_y = inner_bottom - int(src_size * 1.5)
    body_top = orn_y + (40 if kind == "sq" else 52)
    gap_src = 30 if kind == "sq" else 34

    sub_fit = None
    body_limit = src_y - gap_src
    if job.get("sub"):
        sf, slines, ssize, slh = fit(job["sub"], "Amiri-Regular.ttf", body_max_w, 300,
                                     start=46 if kind == "sq" else 52, floor=26, lh=1.8)
        sub_h = block_height(slines, ssize, slh)
        sub_fit = (sf, slines, ssize, slh, sub_h)
        body_limit = body_limit - sub_h - (24 if kind == "sq" else 20)

    body_h = max(90, body_limit - body_top)
    start = 74 if kind == "sq" else 84
    # حجم خط تلقائي: أصغّر لحد ما النص يدخل جوّه الإطار بمسافة أمان،
    # وبعد كده لو لسه طويل أقلّل تباعد السطور. مفيش نص يعدّي الإطار.
    bsize, blh = start, 2.12
    for lh_try in (2.12, 1.95, 1.8, 1.68):
        bsize, blh = start, lh_try
        while bsize > 22:
            bf = font("Amiri-Regular.ttf", bsize)
            blines = wrap(job["text"], bf, body_max_w)
            bh = block_height(blines, bsize, blh)
            if bh <= body_h:
                break
            bsize -= 2
        if bh <= body_h:
            break
    bf = font("Amiri-Regular.ttf", bsize)
    blines = wrap(job["text"], bf, body_max_w)
    bh = block_height(blines, bsize, blh)
    y = body_top + max(0, (body_h - bh) // 2)
    y = min(y, body_top + max(0, body_h - bh))
    y = draw_block(canvas, blines, bf, bsize, blh, y, WHITE)
    if sub_fit:
        sf, slines, ssize, slh, sub_h = sub_fit
        draw_block(canvas, slines, sf, ssize, slh, body_limit + (24 if kind == "sq" else 20),
                   CREAM, glow_radius=8)

    if job.get("source"):
        glow_text(canvas, (cx, src_y), job["source"], src_f, (*CREAM, 190), radius=8)

    band = vgrad((W, H), 0, 175, (4, 7, 13)).crop((0, wm_y - 34, W, H))
    canvas.alpha_composite(band, (0, wm_y - 34))
    watermark_row(canvas, wm_y, size=30 if kind == "sq" else 34)
    if job.get("page"):
        pf = cairo(24 if kind == "sq" else 28, "SemiBold")
        ImageDraw.Draw(canvas).text((box[0] + 26, box[3] - 54), job["page"], font=pf,
                                    fill=(*GOLD, 170), anchor="la", direction="rtl", language="ar")

    canvas = grain(canvas)
    os.makedirs(os.path.dirname(job["out"]), exist_ok=True)
    canvas.convert("RGB").save(job["out"], quality=95, subsampling=1)
    return job["out"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.job:
        for j in json.load(open(a.job, encoding="utf-8")):
            print(build(j))
    elif a.selftest:
        print(build({"kind": "sq", "bg": os.path.join(HERE, "bg/sq-arch.jpg"),
                     "kicker": "سلسلة الأذكار · ٢", "title": "آيَةُ الْكُرْسِيِّ",
                     "text": "مَنْ قَالَهَا حِينَ يُصْبِحُ أُجِيرَ مِنَ الْجِنِّ حَتَّى يُمْسِيَ",
                     "source": "رواه الحاكم، وحسّنه الألباني", "page": "٢ / ٥",
                     "out": os.path.join(HERE, "out/test-sq.png")}))


if __name__ == "__main__":
    main()
