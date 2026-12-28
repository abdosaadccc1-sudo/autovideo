"""غلاف الحلقة من موديل صور سينمائي (Cloudflare Flux عبر cf_image).

الغلاف هو الصورة الوحيدة في مسار القصص اللي مش رسم مسطح: الرسم المتحرك في
الفيديو بيفضل زي ما هو، والغلاف بس بيطلع صورة سينمائية فيها عمق وإضاءة.

القاعدة: الغلاف مايمنعش النشر أبدًا. أي فشل هنا (مفيش مفاتيح، الموديل رجّع
صورة فاضية، تايم أوت) بيرجع `None`، واللي بينده بيرجع للرسم المسطح.
"""
import os

from autovideo import config

# مفردات القصة العربية -> وصف إنجليزي للمشهد. الترتيب مهم: الأخص الأول.
SCENE_WORDS = [
    (("سليمان", "الهدهد", "النملة", "ملكة سبأ", "بلقيس", "الجن"), "Prophet Solomon's legendary ancient kingdom, grand golden palace terraces, a hoopoe bird and a tiny ant in the foreground, distant jinn as mysterious silhouettes, majestic Arabian landscape"),
    (("موسى", "فرعون", "البحر", "العصا", "بني إسرائيل"), "a humble robed figure seen from behind facing a miraculous parted sea, towering turquoise water walls, distant ancient Egyptian silhouettes"),
    (("يوسف", "البئر", "القافلة", "يعقوب"), "an ancient desert well beside a caravan of camels, a young robed figure seen from behind, warm desert sunset"),
    (("كهف", "الكهف", "cave"), "ancient rock cave with a wide opening and warm rays of sunlight"),
    (("صحراء", "رمال", "desert", "sand"), "vast desert with rippled sand dunes"),
    (("بحر", "محيط", "سفينة", "نهر", "بحيرة"), "dramatic sea or river landscape with sparkling water"),
    (("جبل", "جبال", "صخر"), "majestic sandstone rock formations and distant mountains"),
    (("نخيل", "نخل"), "tall date palm trees around an ancient Arabian settlement"),
    (("بيوت", "بيت", "قرية", "مدينة", "قصر"), "beautiful ancient Arabian city with ornate palace architecture"),
    (("جمال", "جمل", "إبل"), "a caravan of camels crossing a golden desert"),
    (("غنم", " sheep", "خراف"), "a flock of sheep in a peaceful pastoral valley"),
    (("ليل", "نجوم", "قمر"), "deep blue night sky full of sparkling stars"),
    (("فجر", "شروق"), "soft pink dawn light over an ancient landscape"),
    (("غروب", "شمس", "أصيل"), "dramatic golden sunset light"),
    (("نور", "ضوء"), "warm sunbeams cutting through the air"),
    (("ماء", "بئر", "عين"), "a small spring of crystal clear water"),
    (("رجال", "ثلاثة", "فتية", "شباب"), "robed faceless figures standing with their backs to the camera"),
    (("نام", "نائم", "رقود"), "figures sleeping peacefully on the ground wrapped in wool blankets"),
]

TAIL = ("premium cinematic storybook cartoon illustration, subtly stylized 3D animation look, " 
        "vibrant rich colors, warm golden rim lighting, dramatic blue sky, detailed expressive scenery, " 
        "beautiful polished family-friendly animated movie art direction, epic wide composition, " 
        "Arabian historical fantasy atmosphere, all human characters shown from behind or in profile " 
        "with completely featureless smooth faces, no eyes nose or mouth, modest historically inspired robes, " 
        "strong clear focal subject, foreground-midground-background depth, crisp high detail, " 
        "no text, no letters, no typography, no watermark, 16:9 landscape")


TIME_WORDS = [
    (("ليل", "نجوم", "قمر"), "at night under a starry sky"),
    (("فجر", "شروق"), "at dawn"),
    (("غروب", "أصيل", "شمس"), "at golden hour"),
]

MOOD_TAIL = {
    "night": "cool moonlit palette, deep blues",
    "dawn": "soft pastel dawn palette",
    "gold": "warm golden palette",
}


def _scan(text):
    t = str(text or "")
    found, times = [], []
    for keys, en in SCENE_WORDS:
        if any(k in t for k in keys) and en not in found:
            found.append(en)
    for keys, en in TIME_WORDS:
        if any(k in t for k in keys) and en not in times:
            times.append(en)
    return found, times


def scene_for(doc, section=None):
    """وصف المشهد من القصة: عنوان + أقوى قسم (أو قسم محدد)."""
    rows = list(getattr(doc, "sections", []) or [])
    head = str(getattr(doc, "title", "") or "")
    # اقرأ القصة كلها لا أول قسمين فقط؛ المشهد الأهم قد يظهر لاحقًا.
    chunks = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            chunks.extend(str(x) for x in row)
        else:
            chunks.append(str(row))
    body = " ".join(chunks)
    if section:
        try:
            body += " " + " ".join(str(x) for x in rows[int(section) - 1][1])
        except Exception:
            pass
    found, times = _scan(head + " " + body)
    if not found:
        found = ["vast desert with rippled sand dunes", "robed figures standing with their backs to the camera"]
    return found[:5], (times[0] if times else "at golden hour")


def cover_prompt(doc, section=None):
    """برومبت إنجليزي سينمائي طويل للغلاف."""
    found, when = scene_for(doc, section)
    parts = ["ancient Arabian setting", when]
    parts += found
    parts.append(TAIL)
    return ", ".join(p for p in parts if p)


def _candidates(cfg):
    """كل اعتماد كلاودفلير متاح، واحد واحد.

    `cf_image.pool` بيرجّع `cf_ai_token` لوحده لو موجود، وبيتجاهل `cf_pool`.
    هنا بنجمع الكل عشان نجرّب كل حساب بنفسه: واحد منهم ممكن يكون شغال والتاني
    بيرجّع 7003 (رقم حساب مش بيروت).
    """
    out = []
    acc = str(cfg.get("cf_account") or "").strip()

    def add(tok, acct, label):
        tok, acct = str(tok or "").strip(), str(acct or "").strip()
        if tok and acct and (tok, acct) not in [(t, a) for t, a, _ in out]:
            out.append((tok, acct, label))

    for i, e in enumerate(cfg.get("cf_pool") or [], 1):
        if isinstance(e, dict):
            add(e.get("token"), e.get("account"), "cf_pool#%d" % i)
    add(cfg.get("cf_ai_token"), acc, "cf_ai_token")
    add(cfg.get("cf_token"), acc, "cf_token")
    return out


def _usable(path):
    """صورة موجودة، مش فاضية، ومقاسها معقول."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < 8000:
            return False
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            im = im.convert("RGB")
            if im.size[0] < 900 or im.size[1] < 500:
                return False
            st = ImageStat.Stat(im)
            return max(st.stddev) > 8.0      # صورة فاضية/لون واحد بترجع قريب من صفر
    except Exception:
        return False


def _fit(path, w=1280, h=720):
    """قصّ لنسبة 16:9 + resize للمقاس النهائي."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        tw, th = im.size
        want = w / float(h)
        have = tw / float(th)
        if have > want:                       # أعرض من اللازم: نقص من الجانبين
            nw = int(round(th * want))
            left = (tw - nw) // 2
            im = im.crop((left, 0, left + nw, th))
        elif have < want:                     # أطول من اللازم: نقص من فوق وتحت
            nh = int(round(tw / want))
            top = (th - nh) // 2
            im = im.crop((0, top, tw, top + nh))
        if im.size != (w, h):
            im = im.resize((w, h), Image.LANCZOS)
        im.save(path, quality=92, optimize=True, subsampling=1)
    return path


def render_cover_ai(doc, out, cfg=None, section=None, log=print):
    """غلاف من الموديل. بيرجع المسار، أو None لو فشل (واللي بينده يعمل fallback)."""
    cfg = config.CFG if cfg is None else cfg
    try:
        from autovideo.media import cf_image
    except Exception as e:
        raise RuntimeError("import cf_image: %r" % (e,))
    cands = _candidates(cfg)
    if not cands:
        raise RuntimeError("no cloudflare keys in config.json (cf_pool/cf_token/cf_account)")
    prompt = cover_prompt(doc, section)
    log("COVER-AI prompt: %s" % prompt)
    tmp = str(out) + ".raw.jpg"
    tried, last = [], ""
    ok = False
    for tok, acct, label in cands:
        # كل محاولة باعتماد واحد بس: نستبدل الاعتمادات في نسخة من الإعداد
        one = dict(cfg)
        one.pop("cf_pool", None)
        one["cf_ai_token"] = tok
        one["cf_account"] = acct
        # cf_image بيقفل كل التوكنات بعد أول فشل (`_off`)، فبنصفّر الحالة
        # قبل كل اعتماد عشان كل واحد يتجرّب لوحده فعلاً.
        try:
            cf_image.reset()
        except Exception:
            pass
        said = []

        def _log(m):
            said.append(str(m)[:150])
            log(m)

        try:
            ok = cf_image.generate(prompt, tmp, 1280, 720, one, None, log=_log)
        except Exception as e:
            ok, said = False, [repr(e)[:150]]
        tried.append("%s(%s):%s" % (label, acct[:8], "ok" if ok else (said[-1][:110] if said else "fail")))
        log("COVER-AI: %s -> %s" % (label, "ok" if ok else "fail"))
        if ok:
            break
        last = said[-1] if said else "generate False"
    if not ok:
        raise RuntimeError("all cloudflare entries failed: " + " | ".join(tried)[:400])
    if not _usable(tmp):
        raise RuntimeError("image rejected as unusable (size or blank)")
    os.replace(tmp, str(out))
    _fit(str(out))
    log("COVER-AI: %s (%d بايت)" % (out, os.path.getsize(str(out))))
    return str(out)
