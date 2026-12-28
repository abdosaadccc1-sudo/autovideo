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
    (("كهف", "الكهف", "cave"), "ancient rock cave with a wide opening"),
    (("صحراء", "رمال", "desert", "sand"), "vast desert with rippled sand dunes"),
    (("بحر", "محيط", "سفينة", "نهر", "بحيرة"), "calm water and a distant shoreline"),
    (("جبل", "جبال", "صخر"), "sandstone rock formations and distant mountains"),
    (("نخيل", "نخل"), "tall date palm trees"),
    (("بيوت", "بيت", "قرية", "مدينة", "قصر"), "mud-brick village houses with domed roofs"),
    (("جمال", "جمل", "إبل"), "a herd of resting camels"),
    (("غنم", " sheep", "خراف"), "a flock of sheep"),
    (("بقر", " cows"), "grazing cattle"),
    (("ليل", "نجوم", "قمر"), "deep blue night sky full of stars"),
    (("فجر", "شروق"), "soft pink dawn light"),
    (("غروب", "شمس", "أصيل"), "golden sunset light"),
    (("نور", "ضوء"), "warm sunbeams cutting through the air"),
    (("ماء", "بئر", "عين"), "a small spring of water"),
    (("رجال", "ثلاثة", "فتية", "شباب"), "robed figures standing with their backs to the camera"),
    (("نام", "نائم", "رقود"), "figures sleeping on the ground wrapped in wool blankets"),
]

TAIL = ("cinematic wide shot, epic composition, dramatic rim lighting, long shadows, "
        "dust motes in the light, rich amber and teal color grading, ultra detailed, "
        "photorealistic, 35mm film, shallow depth of field, no text, no letters, no watermark")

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
    body = " ".join(str(x) for row in rows[:2] for x in (row[1] if isinstance(row, (list, tuple)) else [row]))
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


POLL_URL = ("https://image.pollinations.ai/prompt/%s"
            "?width=1024&height=576&nologo=true&model=flux&seed=%d")


def _pollinations(prompt, out, log=print, tries=3, wait=22, strip=46):
    """مزوّد بديل مجاني لما كلاودفلير يقع. بيرجع مسار صورة أو None.

    الحصة المجانية صورة كل ~٤٥ ثانية، فبنعيد المحاولة ببذرة جديدة. الصورة
    بتيجي 1024×576 وفيها لوجو تحت يمين، فبنقصّ شريط من تحت قبل الاستخدام.
    """
    import time
    import urllib.parse

    try:
        import requests
    except Exception as e:
        log("COVER-AI pollinations: requests مش موجود (%r)" % (e,))
        return None
    from PIL import Image

    tmp = str(out) + ".poll.jpg"
    for a in range(max(1, tries)):
        url = POLL_URL % (urllib.parse.quote(prompt), 7000 + a * 131)
        try:
            r = requests.get(url, timeout=90)
            body = r.content or b""
            if r.status_code == 200 and len(body) > 20000:
                with open(tmp, "wb") as f:
                    f.write(body)
                with Image.open(tmp) as im:
                    im = im.convert("RGB")
                    w, h = im.size
                    if h > strip + 200:
                        im = im.crop((0, 0, w, h - strip))
                    im.save(tmp, quality=92, subsampling=1)
                log("COVER-AI pollinations: ok (%d بايت)" % os.path.getsize(tmp))
                return tmp
            log("COVER-AI pollinations %d: HTTP %s (%d بايت)"
                % (a + 1, r.status_code, len(body)))
        except Exception as e:
            log("COVER-AI pollinations %d: %r" % (a + 1, e))
        if a + 1 < tries:
            time.sleep(wait)
    return None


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
        note = "cloudflare failed: " + " | ".join(tried)[:260]
        log("COVER-AI: %s - بنجرّب Pollinations" % note)
        got = _pollinations(prompt, str(out), log=log)
        if got and _usable(got):
            os.replace(got, str(out))
            _fit(str(out))
            log("COVER-AI(pollinations): %s (%d بايت)" % (out, os.path.getsize(str(out))))
            return str(out)
        raise RuntimeError(note + " | pollinations failed")
    if not _usable(tmp):
        raise RuntimeError("image rejected as unusable (size or blank)")
    os.replace(tmp, str(out))
    _fit(str(out))
    log("COVER-AI: %s (%d بايت)" % (out, os.path.getsize(str(out))))
    return str(out)
