"""رسم شرائح الكاروسيل بـHTML/CSS على Chrome headless.

ليه مش Pillow: Pillow من غير libraqm بيرسم العربي مقطّع، والخطوط اللي فيها
حركات (الآيات) بتطلع مبعوجة. Chrome بيعمل تشكيل عربي كامل، فالنص القرآني
بيطلع مظبوط بعلاماته.

قاعدة المصدر: الملف ده **ما بيألّفش نص ديني**. النص بيوصله جاهز من
`explain.build` (آية من النص العثماني + تفسير من الكاش المثبت). هنا بس
بيترسم. أي حاجة ناقصة = PermanentError، مفيش ملء فراغ.

الخطوط:
- نص الآية والتفسير: NotoNaskhArabic (في الريبو، وتشكيله سليم).
- العناوين: ArefRuqaa-Bold.
خط Amiri Quran مستخدمش لأن نسخته المتاحة ناقصة جداول تموضع الحركات،
فالفتحة والشدة بتطلع فوق الحرف بعيد عنه.
"""
import base64
import html
import os
import shutil
import subprocess
import tempfile

from autovideo.errors import PermanentError

_BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
FONT_DIR = os.path.join(_BASE, "assets", "fonts")
FONT_BODY = os.path.join(FONT_DIR, "NotoNaskhArabic.ttf")
FONT_DISPLAY = os.path.join(FONT_DIR, "ArefRuqaa-Bold.ttf")

WIDTH, HEIGHT = 1080, 1350     # ٤:٥ زي كاروسيل إنستجرام
SIZE = WIDTH                   # للتوافق مع الاختبارات القديمة
SCALE = 2                      # نرسم ٢x ونصغّر، عشان النص يطلع حاد
SIDE_MARGIN = 80               # أقل هامش جانبي مسموح
SAFE_TOP, SAFE_BOTTOM = 190, 210   # منطقة آمنة للنص فوق وتحت
SOURCE_MUYASSAR = "التفسير الميسّر"
SOURCE_SAADI = "تفسير السعدي"

_SHADOW = ("0 5px 22px rgba(0,0,0,.95), 0 3px 12px rgba(0,0,0,.92), "
           "0 1px 5px rgba(0,0,0,.9), 0 0 3px rgba(0,0,0,.95), 0 0 1px #000")
# للنصوص الصغيرة: ظل ضيق، عشان ظل الـ22px ميبقى هو اللي بيتقرا بدل الحرف
_SHADOW_S = ("0 2px 6px rgba(0,0,0,.9), 0 1px 3px rgba(0,0,0,.9), "
             "0 0 2px rgba(0,0,0,.85)")


def _b64(path, mime):
    with open(path, "rb") as fh:
        return "data:%s;base64,%s" % (mime, base64.b64encode(fh.read()).decode())


def chrome_binary():
    """مسار Chrome/Chromium، أو PermanentError لو مش متاح."""
    for name in (os.environ.get("CHROME_BIN"), "google-chrome", "google-chrome-stable",
                 "chromium", "chromium-browser", "chrome"):
        if not name:
            continue
        path = name if os.path.isabs(name) else shutil.which(name)
        if path and os.path.exists(path):
            return path
    raise PermanentError(
        "مفيش Chrome/Chromium على الجهاز - رسم ستايل e محتاج متصفح "
        "(ثبّت google-chrome أو اضبط CHROME_BIN)")


def cover_crop(im, size=(WIDTH, HEIGHT)):
    """يغطّي المقاس المطلوب من غير تشويه: نسبة واحدة، واقتصاص من النص."""
    tw, th = size
    ratio = max(tw / im.width, th / im.height)
    nw, nh = max(tw, int(round(im.width * ratio))), max(th, int(round(im.height * ratio)))
    im = im.resize((nw, nh))
    left, top = (nw - tw) // 2, (nh - th) // 2
    return im.crop((left, top, left + tw, top + th))


def _bg_css(bg, trim_bottom=False):
    """خلفية الشريحة كـdata-uri، بأي مقاس ونسبة (WebP/PNG/JPEG).

    الصور الجاية من برّه (تصميم ميوز) بتتحوّل PNG وتتغطّى ١٠٨٠×١٣٥٠ من غير
    تشويه. `trim_bottom` بيشيل شريط العلامة المائية بتاع التوليد الآلي بس.
    """
    if not bg:
        return "background:#0a1418;"
    if not os.path.exists(bg):
        raise PermanentError("خلفية الشريحة مش موجودة: %s" % bg)
    from PIL import Image
    im = Image.open(bg)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, (10, 20, 24))
        flat.paste(im, mask=im.split()[-1])
        im = flat
    else:
        im = im.convert("RGB")
    if trim_bottom:
        im = im.crop((0, 0, im.width, int(im.height * 0.93)))
    im = cover_crop(im)
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    try:
        im.save(tmp.name, "PNG")
        return "background-image:url(%s);background-size:cover;background-position:center;" \
            % _b64(tmp.name, "image/png")
    finally:
        os.unlink(tmp.name)


def _css(bg, trim_bottom=False, strength=0.50):
    return """
@font-face {{ font-family:'Body'; src:url({body}) format('truetype'); }}
@font-face {{ font-family:'Display'; src:url({display}) format('truetype'); }}
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ width:{w}px; height:{h}px; }}
.slide {{ position:relative; width:{w}px; height:{h}px; overflow:hidden;
  direction:rtl; {bg} }}
.panel {{ position:absolute; z-index:1; pointer-events:none;
  background:radial-gradient(ellipse 78% 62% at 50% 50%,
    rgba(0,0,0,{s0}) 0%, rgba(0,0,0,{s1}) 42%,
    rgba(0,0,0,{s2}) 62%, rgba(0,0,0,0) 78%); }}
.panel-top {{ background:radial-gradient(ellipse 82% 58% at 50% 26%,
    rgba(0,0,0,{s0}) 0%, rgba(0,0,0,{s1}) 44%,
    rgba(0,0,0,{s2}) 64%, rgba(0,0,0,0) 80%); }}
.mid-narrow {{ left:140px; right:140px; }}
.mid-top {{ top:{safe_top}px; bottom:auto; height:46%; justify-content:flex-start; }}
.gold {{ background:linear-gradient(180deg,#fff3d0 0%,#f6dd9f 46%,#d4a94a 100%);
  -webkit-background-clip:text; background-clip:text; color:transparent;
  filter:drop-shadow(0 4px 12px rgba(0,0,0,.9)) drop-shadow(0 1px 3px rgba(0,0,0,.85)); }}
.ribbon {{ position:absolute; z-index:2; top:56px; left:0; right:0; text-align:center;
  font-family:'Display'; font-size:36px; color:#f6e3b0; text-shadow:{shs};
  padding:12px 0 14px;
  background:radial-gradient(ellipse 46% 100% at 50% 50%, rgba(0,0,0,.62) 0%,
    rgba(0,0,0,.42) 52%, rgba(0,0,0,0) 78%); }}
.ribbon:before,.ribbon:after {{ content:'◆'; font-size:16px; color:#deb860;
  margin:0 18px; vertical-align:middle; }}
.mid {{ position:absolute; z-index:2; left:{m}px; right:{m}px; top:{safe_top}px; bottom:{safe_bottom}px;
  display:flex; flex-direction:column; justify-content:center; text-align:center; }}
.name {{ font-family:'Display'; font-size:126px; line-height:1.35; }}
.tag {{ margin-top:30px; font-family:'Display'; font-size:54px; color:#f6e6b8; text-shadow:{shs}; }}
.verse {{ font-family:'Body'; font-size:96px; line-height:1.75; color:#fff8e7; text-shadow:{sh}; }}
.ref {{ margin-top:34px; font-family:'Display'; font-size:52px; color:#f3e3b6; text-shadow:{shs}; }}
.body {{ font-family:'Body'; font-size:72px; line-height:1.7; color:#ffffff;
  text-shadow:0 4px 20px rgba(0,0,0,.98), 0 3px 12px rgba(0,0,0,.98),
  0 2px 6px rgba(0,0,0,.95), 0 0 4px rgba(0,0,0,.95), 0 0 1px #000; }}
.src {{ margin-top:36px; font-family:'Body'; font-size:40px; color:#fff3d6; text-shadow:{shs}; }}
.src2 {{ margin-top:12px; font-family:'Body'; font-size:38px; color:#ffefc9; text-shadow:{shs}; }}
.cta {{ font-family:'Display'; font-size:88px; }}
.pill {{ margin-top:64px; display:inline-block; border:2px solid #deb860;
  border-radius:44px; padding:20px 64px; font-family:'Display'; font-size:46px;
  letter-spacing:1.5px; white-space:nowrap; color:#fff3cf; text-shadow:{shs};
  background:rgba(0,0,0,.22); }}
.frame1 {{ position:absolute; z-index:1; inset:26px; border:3px solid rgba(222,184,96,.85); border-radius:6px; }}
.frame2 {{ position:absolute; z-index:1; inset:38px; border:1px solid rgba(222,184,96,.55); border-radius:4px; }}
""".format(body=_b64(FONT_BODY, "font/ttf"), display=_b64(FONT_DISPLAY, "font/ttf"),
           w=WIDTH, h=HEIGHT, m=SIDE_MARGIN, safe_top=SAFE_TOP,
           safe_bottom=SAFE_BOTTOM, bg=_bg_css(bg, trim_bottom=trim_bottom),
           sh=_SHADOW, shs=_SHADOW_S, s0=strength, s1=round(strength * .82, 2),
           s2=round(strength * .5, 2))


def slide_html(role, body="", sub="", account="حكايات النور", tagline="وقفة مع آية",
               source=SOURCE_MUYASSAR, frame=False, bg=None, trim_bottom=False,
               scrim="soft", pos="center"):
    """HTML الشريحة الواحدة. مفيش أي نص ديني بيتولد هنا."""
    e = html.escape
    if scrim not in ("soft", "strong", "max", "none", "top"):
        raise PermanentError("نوع scrim غير معروف: %s" % scrim)
    mid = "mid mid-top" if pos == "top" else "mid"
    inner = ""
    if scrim != "none":
        # التعتيم على صندوق النص بس، بحواف بتدوب لصفر حواليه
        strength = {"strong": 0.65, "max": 0.70}.get(scrim, 0.50)
        top_inset = SAFE_TOP - 150
        bot_inset = SAFE_BOTTOM - 150 if pos != "top" else HEIGHT - SAFE_TOP - 460
        cls = "panel panel-top" if pos == "top" else "panel"
        inner += ("<div class='%s' style='left:%dpx;right:%dpx;top:%dpx;bottom:%dpx'></div>"
                  % (cls, SIDE_MARGIN - 150, SIDE_MARGIN - 150, top_inset, bot_inset))
    if frame:
        inner += "<div class='frame1'></div><div class='frame2'></div>"
    if role == "cover":
        # العنوان الفرعي بيصغّر لو طويل (أسماء تصنيفات الأذكار أطول من «وقفة مع آية»)
        tn = len(tagline or "")
        tsize = 54 if tn <= 14 else (44 if tn <= 22 else (36 if tn <= 30 else 30))
        inner += ("<div class='%s'><div class='name gold'>%s</div>"
                  "<div class='tag' style='font-size:%dpx'>%s</div></div>"
                  % (mid, e(account), tsize, e(tagline)))
    elif role == "verse":
        if not body:
            raise PermanentError("شريحة الآية من غير نص")
        # الآية الطويلة بتصغّر لوحدها: ٩٦px للقصير لحد ٥٤px للطويل،
        # عشان ماتتقطعش من فوق ولا تحت على ١٠٨٠×١٣٥٠.
        n = len(body)
        size = 96 if n <= 90 else (84 if n <= 140 else (72 if n <= 200 else (62 if n <= 270 else (54 if n <= 360 else 44))))
        inner += ("<div class='%s'><div class='verse' style='font-size:%dpx'>%s</div>%s</div>"
                  % (mid, size, e(body),
                     ("<div class='ref'>%s</div>" % e(sub)) if sub else ""))
    elif role == "body":
        if not body:
            raise PermanentError("شريحة التفسير من غير نص")
        inner += ("<div class='ribbon'>%s</div><div class='%s mid-narrow'>"
                  "<div class='body'>%s</div><div class='src'>المصدر: %s</div>%s</div>"
                  % (e(account), mid, e(body), e(source),
                     ("<div class='src2'>%s</div>" % e(sub)) if sub else ""))
    elif role == "cta":
        inner += ("<div class='ribbon'>%s</div><div class='%s'>"
                  "<div class='cta gold'>%s</div><div class='pill'>الشريحة الجاية ←</div></div>"
                  % (e(account), mid, e(body or "تابعونا للمزيد")))
    else:
        raise PermanentError("نوع شريحة غير معروف: %s" % role)
    return ("<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'>"
            "<style>%s</style></head><body><div class='slide'>%s</div></body></html>"
            % (_css(bg, trim_bottom, {"strong": 0.65, "max": 0.70}.get(scrim, 0.50)), inner))


def render(style, role, body, path, sub="", bg=None, source=SOURCE_MUYASSAR,
           frame=False, trim_bottom=False, scrim="soft", pos="center",
           account=None, tagline=None):
    """يرسم شريحة واحدة ويحفظها في `path`. متوافق مع `explain.build(render_fn=...)`."""
    chrome = chrome_binary()
    kw = {}
    if account:
        kw["account"] = account
    if tagline:
        kw["tagline"] = tagline
    doc = slide_html(role, body, sub=sub, bg=bg, source=source, frame=frame,
                     trim_bottom=trim_bottom, scrim=scrim, pos=pos, **kw)
    work = tempfile.mkdtemp(prefix="carousel-html-")
    html_path = os.path.join(work, "slide.html")
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    big = os.path.join(work, "slide_2x.png")
    subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox",
                    "--hide-scrollbars", "--force-device-scale-factor=%d" % SCALE,
                    "--window-size=%d,%d" % (WIDTH, HEIGHT),
                    "--screenshot=%s" % big, "file://" + html_path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=120)
    from PIL import Image
    im = Image.open(big).convert("RGB")
    if im.size != (WIDTH * SCALE, HEIGHT * SCALE):
        raise PermanentError("مقاس صورة Chrome غير متوقع: %s" % (im.size,))
    im = im.resize((WIDTH, HEIGHT), Image.LANCZOS)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    if str(path).lower().endswith((".jpg", ".jpeg")):
        im.save(path, quality=92)
    else:
        im.save(path)
    shutil.rmtree(work, ignore_errors=True)
    return path


def ref_line(key):
    """«سورة الشرح، الآية 5» من «94:5» — اسم السورة من خريطة المشروع."""
    from autovideo.carousel import explain
    try:
        s, a = str(key).split(":")
        name = explain.surah_name(int(s))
    except (ValueError, TypeError):
        return ""
    return ("سورة %s، الآية %s" % (name, a)) if name else ""


def _bg_from_pool(bg_dir=None):
    """خلفية من pool متخزن (احتياطي لو التوليد فشل أو اتأخر)."""
    from autovideo import config
    from autovideo.carousel import photos
    folder = bg_dir or os.path.join(config.BASE, "assets", "carousel_bg")
    files = photos.ensure(folder)
    if not files:
        raise PermanentError("مفيش خلفيات في الـpool: %s" % folder)
    return files[0]


def main(argv=None):
    """بناء كاروسيل ستايل e: خلفية جاهزة (--background) أو توليد (--generate).

    python -m autovideo.carousel.html_render --verse 94:5 --out /tmp/e \
        --background /path/design.webp
    """
    import argparse
    from autovideo.carousel import explain

    ap = argparse.ArgumentParser(prog="python -m autovideo.carousel.html_render")
    ap.add_argument("--verse", required=True, help="مفتاح الآية، مثال 94:5")
    ap.add_argument("--out", default="/tmp/carousel-e", help="مجلد الخروج")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--background", help="صورة خلفية جاهزة (من تصميم ميوز)")
    src.add_argument("--generate", action="store_true",
                     help="ولّد الخلفية بـPollinations (خطة ب)")
    ap.add_argument("--source", default=SOURCE_MUYASSAR, help="اسم مصدر التفسير")
    ap.add_argument("--frame", action="store_true",
                    help="إطار ذهبي من عندنا (مش بيتضاف لو الخلفية فيها إطار)")
    ap.add_argument("--trim-bottom", action="store_true",
                    help="شيل شريط العلامة المائية (للمولّد آليًا بس)")
    args = ap.parse_args(argv)

    bg = args.background
    if args.generate and not bg:
        from autovideo.carousel import photos
        made = photos.generate(1) if hasattr(photos, "generate") else None
        bg = made[0] if made else _bg_from_pool()
    if not bg:
        raise PermanentError("لازم --background <مسار> أو --generate")
    # لو الخلفية جاهزة وفيها إطار مرسوم، منضيفش إطار تاني فوقه
    frame = args.frame and not args.background

    text = explain.verse(args.verse)
    parts = explain.split(explain.tafsir_for(args.verse))
    if not parts:
        raise PermanentError("مفيش تفسير للآية %s" % args.verse)
    ref = ref_line(args.verse)
    plan = [("cover", "", ""), ("verse", text, ref)]
    plan += [("body", part, ref) for part in parts]
    plan += [("cta", "تابعونا للمزيد", "")]

    os.makedirs(args.out, exist_ok=True)
    out = []
    for i, (role, body, sub) in enumerate(plan, start=1):
        path = os.path.join(args.out, "style_e_%02d_%s.png" % (i, role))
        render("e", role, body, path, sub=sub, bg=bg, source=args.source,
               frame=frame, trim_bottom=args.trim_bottom)
        out.append(path)
        print("رسمت %s" % path)
    print("CAROUSEL e: %d شريحة، خلفية %s" % (len(out), bg))
    return out


if __name__ == "__main__":
    main()
