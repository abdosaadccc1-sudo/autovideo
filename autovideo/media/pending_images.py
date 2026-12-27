"""صور جاهزة في مجلد ثابت: خطة بديلة لما Cloudflare وPollinations يفشلوا.

الترتيب في الصورة: Cloudflare، بعده Pollinations، وبعدهم الصور الجاهزة دي،
وبعدهم الاستلاف من مشهد جار (لو مسموح) أو الفشل زي الأول.

المجلد الافتراضي: assets/pending_images (أو pending_images_dir في الإعدادات).
الملفات بتتقري بالترتيب الرقمي في أول الاسم (001.jpg, 002.jpg, ...). لو الصور
أقل من المشاهد، بتتلف من الأول بنفس الترتيب، واللوج بيقول كده. المجلد الفاضي
أو الغلط = مفيش أي تغيير في السلوك القديم.
"""
import os
import re
import urllib.request

from autovideo import config

DEFAULT_DIR = os.path.join("assets", "pending_images")
EXTS = (".jpg", ".jpeg", ".png", ".webp")


def folder(cfg=None):
    """مجلد الصور الجاهزة."""
    cfg = config.CFG if cfg is None else cfg
    p = str(cfg.get("pending_images_dir") or "").strip() or DEFAULT_DIR
    return p if os.path.isabs(p) else os.path.join(config.BASE, p)


def _sort_key(name):
    """الترتيب الرقمي: 001.jpg قبل 2.jpg قبل 10.jpg، وبعدها أبجديًا."""
    m = re.match(r"\s*(\d+)", name)
    return (int(m.group(1)) if m else 10 ** 9, name.lower())


def images(cfg=None):
    """الصور المتاحة بالترتيب الرقمي (قايمة مسارات، فاضية لو مفيش مجلد)."""
    d = folder(cfg)
    try:
        names = [n for n in os.listdir(d)
                 if os.path.splitext(n)[1].lower() in EXTS
                 and os.path.isfile(os.path.join(d, n))]
    except OSError:
        return []
    return [os.path.join(d, n) for n in sorted(names, key=_sort_key)]


def pick(i, cfg=None):
    """صورة المشهد i بالترتيب، ولو الصور أقل من المشاهد بتتلف."""
    pool = images(cfg)
    if not pool:
        return None
    return pool[i % len(pool)]


def _save_frame(src, dst, cfg):
    """يحوّل الصورة لفريم بنفس مقاس الفيديو (تغطية وقص من النص)."""
    from PIL import Image
    from autovideo.media.video import video_size
    vw, vh = video_size(cfg)
    with Image.open(src) as im:
        im = im.convert("RGB")
        scale = max(vw / float(im.width), vh / float(im.height))
        w, h = max(vw, int(round(im.width * scale))), max(vh, int(round(im.height * scale)))
        im = im.resize((w, h), Image.LANCZOS)
        left, top = (w - vw) // 2, (h - vh) // 2
        im.crop((left, top, left + vw, top + vh)).save(dst, "JPEG", quality=92)


_EMPTY_LOGGED = set()


# --- تنزيل الصور أول مرة ---------------------------------------------------
# الريبو مابيشيلش صور بايناري. بدل كده CREDITS.md فيه روابط الصور نفسها،
# وأول استخدام بينزّل الناقص منها. لو النت وقع: سطر لوج واضح والبناء بيكمّل
# زي ما هو (مابيفشلش بسببه).
CREDITS_FILE = "CREDITS.md"
_ENSURED = set()


def _credit_urls(cfg=None):
    """[(اسم الملف، الرابط)] من CREDITS.md بالترتيب."""
    path = os.path.join(folder(cfg), CREDITS_FILE)
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        m = re.match(r"\|\s*(\d{3})\.jpg\s*\|\s*(https?://\S+)\s*\|", line.strip())
        if m:
            out.append((m.group(1) + ".jpg", m.group(2)))
    return out


def _ensure_once(cfg, log):
    """بينزّل الصور الناقصة مرة واحدة في عمر العملية."""
    d = folder(cfg)
    if d in _ENSURED:
        return
    _ENSURED.add(d)
    want = _credit_urls(cfg)
    if not want:
        return
    missing = [(n, u) for n, u in want
               if not (os.path.isfile(os.path.join(d, n))
                       and os.path.getsize(os.path.join(d, n)) > 1000)]
    if not missing:
        return
    log("PENDING IMAGES: downloading %d fallback image(s) into %s" % (len(missing), d))
    ok = 0
    for name, url in missing:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "autovideo-fallback/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            if len(data) < 1000:
                raise ValueError("file too small")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, name), "wb") as f:
                f.write(data)
            ok += 1
        except Exception as e:
            log("PENDING IMAGES: %s could not be downloaded (%s: %s) - continuing without it"
                % (name, type(e).__name__, str(e)[:120]))
    log("PENDING IMAGES: %d/%d downloaded" % (ok, len(missing)))



def use(i, work, cfg=None, log=print):
    """يستخدم صورة المشهد i من المجلد الثابت. True لو اتحطت مكان صورة المشهد."""
    cfg = config.CFG if cfg is None else cfg
    _ensure_once(cfg, log)
    pool = images(cfg)
    if not pool:
        # المجلد الفاضي كان بيعدّي في صمت: البناء يفشل ومفيش سطر يقول
        # إن آخر حل في السلسلة مش موجود أصلًا (تشغيل 131).
        d = folder(cfg)
        if d not in _EMPTY_LOGGED:
            _EMPTY_LOGGED.add(d)
            log("PENDING IMAGES: no ready images in %s - the last fallback "
                "is empty, so a scene whose providers both fail has nothing "
                "left" % d)
        return False
    src = pool[i % len(pool)]
    dst = os.path.join(work, "%d.jpg" % i)
    try:
        _save_frame(src, dst, cfg)
    except Exception as e:
        log("PENDING IMAGES: scene %d: %s could not be used (%r)"
            % (i + 1, src, e))
        return False
    from autovideo.media.images import img_ok
    if not img_ok(dst):
        log("PENDING IMAGES: scene %d: %s came out unusable after conversion"
            % (i + 1, src))
        return False
    log("PENDING IMAGES: scene %d uses the ready image %s from %s (Cloudflare and "
        "Pollinations both failed)" % (i + 1, os.path.basename(src), os.path.dirname(src)))
    if len(pool) < i + 1:
        log("PENDING IMAGES: %d image(s) in the folder for %d scenes - the list "
            "restarts from the first one" % (len(pool), i + 1))
    return True
