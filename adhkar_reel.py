#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, json, argparse, math, requests, urllib.parse, random
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "adhkar_raw_1.json")
FONTS = os.path.join(BASE, "fonts")
W, H = 1080, 1920

def wrap(font, text, maxw):
    words = text.split()
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if cur and font.getlength(test, direction="rtl", language="ar") > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines









def make_image(category, text, count, path):
    from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter
    import os
    try:
        import adhkar_bg
        bgp, st = adhkar_bg.pick_for_reel()
    except Exception:
        bgp, st = None, None
    D = {"color": "#1f1a14", "size": 75, "pos": "center", "ov": 0, "font": "Amiri", "frame": False, "box": True}
    s = dict(D); s.update(st or {})

    reg_font = os.path.join(FONTS, "Amiri-Regular.ttf")
    bold_font = os.path.join(FONTS, "Amiri-Bold.ttf")
    if not os.path.isfile(bold_font): bold_font = reg_font
    cairo_font = os.path.join(FONTS, "Cairo-Regular.ttf")
    if not os.path.isfile(cairo_font): cairo_font = reg_font
    fpath = bold_font
    for suf in ("-Bold.ttf", "-Regular.ttf"):
        c = os.path.join(FONTS, str(s["font"]).replace(" ", "") + suf)
        if os.path.isfile(c): fpath = c; break

    def rgb(h):
        h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    col = rgb(s["color"])
    lum = (0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]) / 255
    dark = lum < 0.5

    if bgp and os.path.exists(bgp):
        img = Image.open(bgp).convert("RGBA")
        img = ImageOps.fit(img, (W, H), Image.Resampling.LANCZOS)
    else:
        old = os.path.join(BASE, "background.jpg")
        if os.path.exists(old):
            img = ImageOps.fit(Image.open(old).convert("RGBA"), (W, H), Image.Resampling.LANCZOS)
        else:
            raise RuntimeError("مفيش خلفيات في adhkar_bgs")

    ov = int(s.get("ov", 0))
    if ov > 0:
        c = (255, 255, 255) if dark else (0, 0, 0)
        img = Image.alpha_composite(img, Image.new("RGBA", (W, H), c + (int(255 * ov / 100),)))

    max_width = W - 240
    n = len(text)
    cap = 45 if n > 800 else 55 if n > 500 else 65 if n > 250 else 110
    font_size = min(int(s["size"]), cap)
    dd = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def wrap_lines(fb):
        lines, cur = [], ""
        for w in text.split():
            t = cur + " " + w if cur else w
            bb = dd.textbbox((0, 0), t, font=fb, direction="rtl", language="ar")
            if (bb[2] - bb[0]) <= max_width: cur = t
            else:
                if cur: lines.append(cur)
                cur = w
        if cur: lines.append(cur)
        return lines

    while True:
        fbody = ImageFont.truetype(fpath, font_size)
        lines = wrap_lines(fbody)
        if len(lines) * int(font_size * 1.5) <= H * 0.55 or font_size <= 30: break
        font_size -= 2

    line_height = int(font_size * 1.5)
    pad = 60
    box_w = max_width + pad * 2
    box_h = len(lines) * line_height + pad * 2
    cy = {"top": 0.27, "center": 0.5, "bottom": 0.73}.get(s["pos"], 0.5) * H
    box_x = (W - box_w) // 2
    box_y = int(min(max(cy - box_h / 2, 300), H - 220 - box_h))

    if s.get("box"):
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fill = (255, 255, 255, 165) if dark else (0, 0, 0, 130)
        ImageDraw.Draw(overlay).rounded_rectangle((box_x, box_y, box_x + box_w, box_y + box_h), radius=40, fill=fill)
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=15))
        img = Image.alpha_composite(img, overlay)
    if s.get("frame"):
        fo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(fo).rectangle((40, 40, W - 40, H - 40), outline=col + (180,), width=4)
        img = Image.alpha_composite(img, fo)

    d = ImageDraw.Draw(img)
    d.text((W // 2, 180), category, font=ImageFont.truetype(fpath, 80), fill=col,
           anchor="mm", direction="rtl", language="ar")
    for i, line in enumerate(lines):
        d.text((W // 2, box_y + pad + i * line_height), line, font=fbody, fill=col,
               anchor="ma", direction="rtl", language="ar")
    if count > 1:
        d.text((W // 2, box_y + box_h + 30), f"(تُقال {count} مرات)",
               font=ImageFont.truetype(cairo_font, 45), fill=(col if not dark else (90, 110, 63)),
               anchor="ma", direction="rtl", language="ar")
    img.convert("RGB").save(path)
    try:
        import brand
        brand.stamp(path)
    except Exception as e:
        print("⚠️ فشل ختم الهوية:", e)
    return len(lines), font_size
