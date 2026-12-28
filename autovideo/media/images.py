"""صور المشاهد: فيديو ستوك، صور AI، ويكيميديا، Pixabay، Unsplash.

نفس ترتيب الاختيار اللي في النسخة القديمة بالظبط:
  1. فيديو ستوك (لو ai_first مقفول)
  2. لقطات AI متعددة لكل مشهد (Cloudflare)
  3. صورة AI واحدة
  4. ويكيميديا كومنز، وبعدها Pixabay، وبعدها Unsplash
  5. وأخيراً إعادة استخدام صورة المشهد اللي قبله بدل ما المشهد يفضل فاضي

المزودون (Cloudflare / ستوك / كومنز) بيتوصلوا من برّه في dict، عشان
media/ ما يعرفش حاجة عن باقي المشروع.
"""
import difflib
import os
import random
import shutil
import subprocess
import threading
import time
import urllib.parse
from io import BytesIO

import requests

from autovideo import config
from autovideo.media import depiction, pending_images, scene_variety
from autovideo.media.video import duration_or_zero, video_size

IMAGE_STYLES = [
    'cinematic documentary photography, warm golden tones, soft natural light, 35mm lens, shallow depth of field',
    'cinematic documentary photography, cool teal and orange color grade, dramatic lighting, 35mm lens',
    'moody cinematic photography, desaturated earthy tones, volumetric light, film grain, wide angle',
    'high contrast cinematic photography, deep shadows, muted blue palette, realistic, sharp focus']

# ستايل واحد لكل الصور. قبل كده كل فيديو كان بياخد ستايل عشوائي من اللي فوق،
# فالصور في نفس الفيديو تطلع بمزاج وإضاءة مختلفة وتبان «مولّدة». الستايل هنا
# وثائقي قصير عشان الموديلات المجانية ما تتوهش في وصف طويل.
DEFAULT_IMAGE_STYLE = ("documentary photograph, cinematic natural light, "
                       "muted warm palette, consistent color grade, 35mm lens")

# قواعد ثابتة بتتضاف بعد قص الوصف، فمستحيل تتقطع بالقصر: من غيرها الصورة
# بتطلع فيها وجوه أو كتابة، وحارس الدقة الشرعية بيعتمد على إن محدش بيتصوّر.
HARD_RULES = ("no text", "no watermark", "no letters", "no signage",
              "no people", "no human figures",
              "no faces", "no depiction of any prophet, companion or angel",
              "no modern objects")

# الأشياء الرمزية: «كورة منصهرة فيها جبال» اتحطّت على مشهد أصحاب الكهف. الموديل
# بيسيب الموضوع الملموس ويرسم رمز لما الوصف يبقى مجرّد، فالفئة دي ممنوعة دايمًا.
SURREAL_RULES = ("no surreal or symbolic objects", "no glowing orbs",
                 "no floating spheres", "no abstract shapes", "no collage",
                 "no split screen", "no illustration")

# ممنوع حيوان في مشهد مالوش حيوان: صورة ميركاتس على مشهد عن راجل بيضحّك الناس.
ANIMAL_RULE = "no animals"

# كلمات بتخلي الوصف مش موضوعًا: لو الوصف كله كده، بناخد الموضوع من حكاية المشهد
ABSTRACT = {
    "fear", "hope", "power", "memory", "silence", "darkness", "light", "time",
    "death", "life", "idea", "feeling", "emotion", "concept", "dream", "history",
    "destiny", "faith", "truth", "justice", "wisdom", "meaning", "spirit",
    "presence", "energy", "symbol", "symbolic", "metaphor", "abstract", "surreal",
}

# كلمات بتوصف شيئًا رمزيًا مش حاجة في الكادر
SYMBOLIC = {
    "sphere", "spheres", "orb", "orbs", "globe", "floating", "hovering",
    "surreal", "symbol", "symbolic", "metaphor", "portal", "hologram",
    "cosmic", "molten", "glowing", "ethereal", "swirl", "vortex",
}

# موضوع ملموس من حكاية المشهد لما الوصف والاستعلام مايدّوش حاجة
AR_SUBJECTS = (
    ("كهف", "cave entrance in a rocky mountain"), ("صخر", "rocky cliffs"),
    ("جبل", "mountain ridge"), ("صحراء", "open desert dunes"),
    ("رمل", "sand dunes"), ("بحر", "open sea"), ("نهر", "river bank"),
    ("بئر", "stone well"), ("مدينة", "old city walls"),
    ("قصر", "stone palace courtyard"), ("بيت", "stone house interior"),
    ("باب", "heavy wooden door"), ("سوق", "old market street"),
    ("سفينة", "wooden ship on water"), ("خيمة", "desert tent"),
    ("نخل", "palm trees"), ("شجر", "old trees"), ("مطر", "rain over stone roofs"),
    ("ليل", "night sky over dark hills"), ("فجر", "dawn light over dunes"),
    ("شمس", "sun over the horizon"), ("قمر", "moon in a clear sky"),
    ("نجوم", "starry night sky"), ("نار", "small fire in the dark"),
    ("مخطوط", "old manuscript pages"), ("كتاب", "open old book"),
    ("حجر", "carved stone blocks"), ("نقش", "ancient stone carvings"),
    ("طريق", "empty road across sand"), ("بستان", "irrigated garden"),
    ("مسافر", "dusty desert road"),
)

# وقت اليوم: جزء من وصف الكادر، وثابت افتراضيًا لو المشهد مالوش إشارة
TIME_WORDS = (
    (("dawn", "sunrise", "فجر", "الفجر", "شروق"), "at dawn"),
    (("sunset", "dusk", "غروب", "المغرب", "غسق"), "at sunset"),
    (("night", "midnight", "ليل", "الليل", "منتصف الليل"), "at night"),
    (("noon", "midday", "ظهر", "الظهيرة"), "at midday"),
    (("morning", "صباح", "الصباح"), "in the morning"),
)
DEFAULT_TIME = "in late afternoon light"

ANIMAL_AR = ("حيوان", "حيوانات", "جمل", "جمال", "خيل", "حصان", "أسد", "طير",
             "طيور", "كلب", "قطة", "ميركاتس", "فيل", "ذئب", "ثعبان", "سمك")

# أقصى طول لوصف المشهد اللي الموديل بيكتبه (image_prompt_max): الوصف الطويل
# بيخلي الموديلات المجانية تسيب الموضوع الأساسي وتضيع في التفاصيل.
PROMPT_MAX_CHARS = 200

# قاعدة المناخ: مشهد مافيهوش ذكر شتاء/ثلج/جليد/برد مايجيبش صورة ثلجية.
# كانت في المرساة بصيغة «إلا لو التعليق ذكرها»، فمشهد بيقول «ليلة باردة»
# كان بيفتح باب الثلج في فيديو صحراوي (تشغيل #35).
CLIMATE_RULES = ("no snow", "no ice", "no polar scenery")

COLD_WORDS = ("snow", "snowy", "snowfall", "ice", "icy", "glacier", "arctic",
              "antarctic", "polar", "winter", "frost", "frozen", "blizzard", "hail",
              "ثلج", "ثلوج", "ثلجية", "جليد", "جليدي", "شتاء", "شتوي", "صقيع",
              "متجمد", "برد", "بارد", "باردة")

SHOT_SUFFIX = ["", ", wide establishing shot", ", close-up detail",
               ", different angle, dramatic lighting", ", low angle shot",
               ", aerial view", ", macro detail, shallow depth of field",
               ", silhouette, golden hour"]

SHOT_LETTERS = ["", "_b", "_c", "_d", "_e", "_f", "_g", "_h"]

# حدود محاولات الصور: جودة الصورة أهم من السرعة، فبنسيب مجال للمحاولة
# التالتة، بس بحد أقصى 10 دقايق للصورة الواحدة (3 × 60 ثانية + نوم 15).
# من غير الحد ده صورة واحدة كانت ممكن تاخد 17 دقيقة (5 × 180 + نوم).
IMAGE_ATTEMPTS = 3
IMAGE_TIMEOUT = 60
IMAGE_SLEEP = 15
IMAGE_DEADLINE = 600

# سياسة الصورة البديلة لما Cloudflare يفشل (429/حصة خلصت).
# صور Pollinations فيها لوجو بتاعهم في الركن اليمين تحت، وهو نفس ركن العلامة
# المائية بتاعتنا: اللوجو بيبان في الفيديو، وبيخلّي فحص العلامة يعدّي غلط.
#   none          المشهد يفشل والبناء يوقف (الافتراضي: أي فيديو بيتنشر)
#   pollinations  زي ما هي، للاختبار بس
#   crop          نقص الشريط اللي تحت فيه اللوجو ونكبّر للطول المطلوب
FALLBACK_MODES = ("none", "pollinations", "crop")
FALLBACK_CROP = 0.10     # نسبة الشريط اللي بيتقص من تحت صورة Pollinations

# Pollinations المجاني بيتظبط على IP: صورة واحدة كل 45 ثانية، وبعدها 402 مع
# Retry-After. بنحترم الهيدر بدل الـ5 ثواني الثابتة، وبنسقّف مجموع الانتظار في
# التشغيل كله عشان يوم صور وحش مايزودش ربع ساعة على البناء.
# تشغيل 131: أربع مشاهد طلبوا في نفس اللحظة. الـfree tier بيدي صورة كل
# 45 ثانية للـIP، فمشهد واحد بياخد دوره والتلاتة التانية 402. الميزانية
# كانت 60 ثانية فخلصت بعد أول انتظار، ومشهدين فشلوا والدور كان لسه جاي.
# الميزانية بقت 15 دقيقة (زي ما التعليق فوق كان بيقصد) والطلبات بقت
# بتتصفّ: اللي ياخد 402 بيسجّل المدة اللي المزود طلبها، واللي بعده
# بيستنى دوره بنفس المدة بدل ما الكل يتخبط في نفس اللحظة.
POLL_WAIT_BUDGET = 900.0
_poll_wait_spent = 0.0
_poll_last = 0.0
_poll_slot = 0.0
_poll_parallel = False
_poll_lock = threading.Lock()


def _retry_after(resp, default):
    """ثواني الانتظار اللي Pollinations طلبتها، وإلا الافتراضي."""
    raw = (getattr(resp, "headers", None) or {}).get("Retry-After") or ""
    try:
        secs = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return max(1.0, min(secs, POLL_WAIT_BUDGET))


def _poll_wait(secs, log):
    """بينتظر في حدود ميزانية التشغيل كلها. False معناها الميزانية خلصت."""
    global _poll_wait_spent
    left = POLL_WAIT_BUDGET - _poll_wait_spent
    if left <= 1.0:
        log("Pollinations wait budget %.0fs used up - not waiting any more this run"
            % POLL_WAIT_BUDGET)
        return False
    wait = min(secs, left)
    _poll_wait_spent += wait
    time.sleep(wait)
    return True


def poll_queue(on=True):
    """الطابور بيتفتح في مرحلة الصور المتوازية بس (build.py)."""
    global _poll_parallel
    _poll_parallel = bool(on)


def _poll_hit(wait):
    """المزود رد بحد (402/429/503): نسجّل المدة اللي طلبها."""
    global _poll_last, _poll_slot
    _poll_last = time.time()
    try:
        _poll_slot = max(_poll_slot, float(wait or 0))
    except (TypeError, ValueError):
        pass


def _poll_slot_wait(log):
    """دور المشهد في طابور Pollinations. False معناها الميزانية خلصت.

    الطابور شغال في مرحلة الصور المتوازية بس: مشهد واحد بيتكلم في
    نفس الوقت، وده اللي بيمنع أربع مشاهد من إنهم ياخدوا 402 كلهم في
    نفس اللحظة. النداء المفرد مابيستناش حد.
    """
    global _poll_last
    if not _poll_parallel:
        return True
    with _poll_lock:
        if _poll_last <= 0 or _poll_slot <= 0:
            return True
        wait = _poll_last + _poll_slot - time.time()
        if wait > 0 and not _poll_wait(wait, log):
            return False
        _poll_last = time.time()
    return True


def fallback_mode(cfg=None):
    """وضع الصورة البديلة من الإعدادات، مع رفض أي قيمة غير معروفة."""
    cfg = config.CFG if cfg is None else cfg
    mode = str(cfg.get("image_fallback") or "none").strip().lower()
    if mode not in FALLBACK_MODES:
        print("image_fallback=%r غير معروف؛ بنستخدم none" % mode, flush=True)
        return "none"
    return mode


def _cover(im, vw, vh):
    """يقصّر/يوسّع الصورة تغطي vw x vh بالظبط (زي force_original_aspect_ratio)."""
    from PIL import Image as _I
    scale = max(vw / float(im.width), vh / float(im.height))
    w, h = max(vw, int(round(im.width * scale))), max(vh, int(round(im.height * scale)))
    im = im.resize((w, h), _I.LANCZOS)
    left, top = (w - vw) // 2, (h - vh) // 2
    return im.crop((left, top, left + vw, top + vh))


def style_for(job_style=None, cfg=None):
    cfg = config.CFG if cfg is None else cfg
    # image_style في الإعدادات بيكسب على ستايل المهمة: المطلوب شكل واحد ثابت
    # لكل المشاهد وكل الفيديوهات، مش اختيار عشوائي لكل واحدة.
    return (str(cfg.get("image_style") or "").strip()
            or job_style or DEFAULT_IMAGE_STYLE)


def _cap(text, limit):
    """يقص الوصف على حد الكلمات من غير ما يقطع كلمة. بيرجع (النص، اتقص؟)."""
    if limit <= 0 or len(text) <= limit:
        return text, False
    cut = text[:limit]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,.;:-"), True


def mentions_cold(scene):
    """هل المشهد نفسه بيتكلم عن شتاء/ثلج/جليد/برد؟"""
    text = " ".join(str((scene or {}).get(k) or "")
                    for k in ("narration", "tts", "image_prompt", "search_query")).lower()
    return any(w in text for w in COLD_WORDS)


def scene_words(scene):
    """كلمات المشهد (كل نصوصه) بحروف صغيرة."""
    return " ".join(str((scene or {}).get(k) or "")
                    for k in ("narration", "tts", "image_prompt", "search_query")).lower()


def mentions_animal(scene):
    """هل المشهد نفسه بيتكلم عن حيوان؟ (لو لأ، «no animals» قاعدة)"""
    text = scene_words(scene)
    if any(w in text for w in ANIMAL_AR):
        return True
    from autovideo.media import relevance
    return bool(relevance.terms(text) & relevance.ANIMALS)


def _rules_for(scene):
    """القواعد الثابتة للمشهد: القواعد العامة + المناخ + نوع المشهد."""
    rules = list(HARD_RULES) + list(SURREAL_RULES)
    if not mentions_animal(scene):
        rules.append(ANIMAL_RULE)
    if not mentions_cold(scene):
        rules += CLIMATE_RULES
    return rules


def _chunk_subject(text):
    """أول جزء ملموس من وصف: بلا كلمات مجرّدة ولا أشياء رمزية."""
    import re as _re
    for chunk in _re.split(r"[,.;]", str(text or "")):
        words = _re.findall(r"[a-z]{3,}", chunk.lower())
        if len(chunk.split()) < 2 or not words:
            continue
        if set(words) & SYMBOLIC:
            continue
        if not (set(words) - ABSTRACT):
            continue
        return " ".join(chunk.split())
    return ""


def subject_from(scene):
    """(الموضوع الملموس، مصدره): image_prompt / search_query / narration / ""."""
    scene = scene or {}
    for key in ("image_prompt", "search_query"):
        cand = _chunk_subject(depiction.strip_names(scene.get(key) or ""))
        if cand:
            return cand, key
    text = scene_words(scene)
    for ar, en in AR_SUBJECTS:
        if ar in text:
            return en, "narration"
    return "", ""


def concrete_subject(scene):
    """موضوع ملموس للمشهد: من وصفه، وإلا من استعلامه، وإلا من حكايته."""
    return subject_from(scene)[0]


def _time_cue(text):
    for cues, phrase in TIME_WORDS:
        if any(c in text for c in cues):
            return phrase
    return ""


def time_of_day(scene, anchor=""):
    """وقت اليوم في الكادر: من المشهد، وإلا من المرساة، وإلا وقت ثابت."""
    return (_time_cue(scene_words(scene)) or _time_cue(str(anchor or "").lower())
            or DEFAULT_TIME)


def is_symbolic(text):
    """هل الوصف بيطلب شيئًا رمزيًا (كورة منصهرة، جسم مضيء طائر...)؟"""
    import re as _re
    return bool(set(_re.findall(r"[a-z]{3,}", str(text or "").lower())) & SYMBOLIC)


def prompt_for(scene, style, anchor=None, cfg=None):
    """البرومبت النهائي: مرساة الموضوع + وصف المشهد + ستايل واحد + قواعد ثابتة.

    المرساة بتمنع الصورة إنها تروح لمنطقة أو مناخ تاني غير اللي في التعليق.
    الوصف بيتقص على image_prompt_max، والقواعد الثابتة (مفيش نص ولا وجوه)
    بتتضاف بعده عشان تفضل موجودة مهما كان الوصف طويل.
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        limit = int(cfg.get("image_prompt_max", PROMPT_MAX_CHARS))
    except (TypeError, ValueError):
        limit = PROMPT_MAX_CHARS
    raw = depiction.safe_description(scene, cfg)
    if is_symbolic(raw):
        # الوصف نفسه بيطلب رمز: بنرميه ونبني على الموضوع الملموس
        print("IMAGE prompt: the scene description asks for a symbolic object - "
              "using the concrete subject instead (%r)" % (raw[:80],), flush=True)
        raw = ""
    base, cut = _cap(raw, limit)
    if cut:
        print("IMAGE prompt shortened: %d -> %d chars (image_prompt_max=%d)"
              % (len(raw), len(base), limit), flush=True)
    subject, source = subject_from(scene)
    if not subject:
        # مفيش موضوع في المشهد: بناخد المكان نفسه كموضوع، مش نسيب المرساة لوحدها
        subject = _chunk_subject(anchor or "") or depiction.neutral_anchor(cfg)
        print("IMAGE prompt: the scene has no concrete subject - using the setting (%r)"
              % (subject[:80],), flush=True)
    # الموضوع من وصف المشهد نفسه بقى جزء من الوصف؛ بنضيفه بس لما ييجي من
    # مكان تاني (استعلام/حكاية)، عشان الوصف مايتكررش والحد الأقصى يفضل شغال.
    parts = []
    if subject and source != "image_prompt" \
            and subject.lower() not in str(base or "").lower():
        parts.append(subject)
    if base:
        parts.append(base)
    body = ", ".join(p for p in parts if p)
    anchor_txt = str(anchor or "").strip().rstrip(" .,")
    if anchor_txt and body:
        out = anchor_txt + ". " + body
    else:
        out = anchor_txt or body
    # الستايل بعد الوصف، وبعده وقت اليوم، والقواعد آخر حاجة (مستحيل تتقطع)
    pieces = [str(style or "").strip(), time_of_day(scene, anchor)]
    pieces += [str(r) for r in _rules_for(scene)]
    for piece in pieces:
        piece = piece.strip()
        if piece and piece.lower() not in out.lower():
            out = (out + ", " + piece) if out else piece
    return out


def _media_of(work, j):
    """ميديا مشهد j: ("video", path) أو ("image", path) أو None."""
    src = os.path.join(work, "%d_src.mp4" % j)
    if os.path.exists(src) and os.path.getsize(src) > 10000:
        return "video", src
    for name in ("%d.jpg" % j, "%d_b.jpg" % j, "%d_c.jpg" % j):
        p = os.path.join(work, name)
        if os.path.exists(p) and os.path.getsize(p) > 5000:
            return "image", p
    return None


def _neighbour(i, work, tries=1, wait=0.0):
    """أقرب مشهد عنده ميديا: اللي قبله الأول، وبعده لو المشهد الأول."""
    order = list(range(i - 1, -1, -1)) + list(range(i + 1, i + 50))
    for attempt in range(max(1, tries)):
        for j in order:
            got = _media_of(work, j)
            if got:
                return j, got
        if attempt + 1 < max(1, tries) and wait > 0:
            # المشاهد بتتنفذ بالتوازي، فممكن الجار لسه ما خلصش
            time.sleep(wait)
    return None, None


def _frame_from_video(src, dst):
    """فريم من مقطع ستوك كصورة، عشان إعادة الاستخدام تبقى لقطة تانية."""
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                            "-ss", "40%", "-i", src, "-frames:v", "1", dst],
                           capture_output=True, timeout=120)
        return r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 5000
    except Exception as e:
        print("reuse frame failed: %r" % (e,), flush=True)
        return False


def _variant_image(src, dst, cfg=None, seed=1):
    """نسخة من صورة مشهد تاني بقص وتكبير مختلفين، عشان ماتبانش نفس اللقطة."""
    try:
        from PIL import Image
        vw, vh = video_size(cfg or {})
        with Image.open(src) as im:
            im = im.convert("RGB")
            w, h = im.size
            cw, ch = int(w * 0.82), int(h * 0.82)
            span_x, span_y = max(1, w - cw), max(1, h - ch)
            dx = span_x // 2 + ((int(seed) % 3) - 1) * (span_x // 2)
            dy = span_y // 2 + (int(seed) % 2) * (span_y // 2)
            dx = max(0, min(span_x, dx))
            dy = max(0, min(span_y, dy))
            im = im.crop((dx, dy, dx + cw, dy + ch)).resize((vw, vh), Image.LANCZOS)
            im.save(dst, format="JPEG", quality=90)
        return True
    except Exception as e:
        print("reuse crop failed: %r" % (e,), flush=True)
        return False


def reuse_neighbour(i, work=None, cfg=None):
    """مفيش ميديا للمشهد: نعيد استخدام ميديا مشهد جار بقص/حركة مختلفة.

    الاستدانة دي **اختيار صريح** (allow_media_reuse، مقفول افتراضيًا): مشهد من
    غير صورة بيفشل البناء بصوت عالي، بدل ما ياخد ميديا مشهد تاني من غير ما حد
    ياخد باله. لما تكون مفتوحة، اللوج بيقول مين استلف من مين.

    المشهد الأول بياخد من اللي بعده. لو مفيش أي ميديا في الفيديو كله،
    بترجع False والبناء بيوقف.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("allow_media_reuse", False):
        print("IMAGE scene %d: no media and allow_media_reuse is off - failing "
              "instead of borrowing another scene's media" % (i + 1), flush=True)
        return False
    try:
        wait = float(cfg.get("image_reuse_wait", 5) or 0)
    except (TypeError, ValueError):
        wait = 5.0
    j, got = _neighbour(i, work, tries=3 if wait > 0 else 1, wait=wait)
    if not got:
        return False
    kind, path = got
    dst_jpg = os.path.join(work, "%d.jpg" % i)
    if kind == "video":
        # فريم من المقطع: لقطة تانية خالص مش نفس الفيديو بيتكرر
        if (_frame_from_video(path, dst_jpg) and img_ok(dst_jpg)
                and _distinct_crop(i, dst_jpg, dst_jpg, work, cfg, print)):
            print("IMAGE scene %d: no media of its own, reusing a frame from scene "
                  "%d's clip (different crop)" % (i + 1, j + 1), flush=True)
            return True
        dst_src = os.path.join(work, "%d_src.mp4" % i)
        try:
            shutil.copyfile(path, dst_src)
        except Exception as e:
            print("IMAGE scene %d: reuse of scene %d's clip failed: %r"
                  % (i + 1, j + 1, e), flush=True)
            return False
        print("IMAGE scene %d: no media of its own, reusing the clip from scene %d"
              % (i + 1, j + 1), flush=True)
        return True
    if not _distinct_crop(i, path, dst_jpg, work, cfg, print):
        return False
    print("IMAGE scene %d: no media of its own, reusing the still from scene %d "
          "(different crop)" % (i + 1, j + 1), flush=True)
    return True


# برومبتات المشاهد في نفس مجلد العمل، لمقارنة التكرار (بيتفرغ مع كل تشغيل)
_PROMPT_LOCK = threading.Lock()
_PROMPTS = {}


def log_prompt(i, prompt, work=None, log=print):
    """سطر البرومبت لكل مشهد، وتحذير لو برومبتين متشابهين جدًا.

    التكرار في الصور ممكن يجي من البرومبت مش من الموديل، والسطر ده بيفرق
    بينهم من غير ما نمنع حاجة.
    """
    log("IMAGE prompt scene %d: %s" % (i + 1, prompt))
    work = work or config.WORK
    dup = None
    with _PROMPT_LOCK:
        seen = _PROMPTS.setdefault(work, {})
        for j, other in list(seen.items()):
            if j == i:
                continue
            ratio = difflib.SequenceMatcher(None, prompt, other).ratio()
            if ratio > 0.90:
                dup = (j, ratio)
                break
        seen[i] = prompt
        if len(seen) > 80:
            for k in sorted(seen)[:len(seen) - 80]:
                seen.pop(k, None)
    if dup:
        log("IMAGE prompt scene %d is %.0f%% similar to scene %d - expect a repeated "
            "image, the prompts are near-identical" % (i + 1, dup[1] * 100, dup[0] + 1))
    return prompt


def diversify_prompt(i, prompt, work=None):
    """برومبت قريب من برومبت مشهد تاني = صورة متكررة: نضيف زاوية مختلفة.

    الموديلات (Cloudflare وPollinations) بتدي نفس الصورة تقريبًا لو البرومبت
    نفسه، فتغيير البرومبت أرخص من إعادة المحاولة بنفس الكلام.
    """
    work = work or config.WORK
    with _PROMPT_LOCK:
        seen = dict(_PROMPTS.get(work, {}))
    worst = None
    for j, other in sorted(seen.items()):
        if j == i:
            continue
        ratio = difflib.SequenceMatcher(None, prompt, other).ratio()
        if ratio > 0.90 and (worst is None or ratio > worst[1]):
            worst = (j, ratio)
    if not worst:
        return prompt
    pick = 1 + (i % max(1, len(SHOT_SUFFIX) - 1))
    suffix = SHOT_SUFFIX[pick] or ", different angle"
    print("IMAGE variety scene %d: prompt was %.0f%% similar to scene %d - added a "
          "different angle (%s)"
          % (i + 1, worst[1] * 100, worst[0] + 1, suffix.strip(", ")), flush=True)
    return prompt + suffix


def img_ok(path):
    """يرفض الصورة الصغيرة أو الفاضية أو السودا/البيضا."""
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            im.load()
            if im.width < 640 or im.height < 360:
                return False
            st = ImageStat.Stat(im.convert("L").resize((64, 36)))
            return st.stddev[0] > 6 and 12 < st.mean[0] < 245
    except Exception:
        return False


# ---------- تنويع الصور: مفيش صورة مشهد تتكرر في نفس الفيديو ----------

def _variety_ok(i, path, work, cfg, log, what):
    """الصورة مش تكرار لصورة مشهد تاني؟ المقبولة بتتسجل. True = مقبولة."""
    reason = scene_variety.check(i, path, work, cfg)
    if reason:
        log("IMAGE variety scene %d: %s %s - not using it"
            % (i + 1, what, reason))
        return False
    scene_variety.register(i, path, work)
    return True


def _distinct_crop(i, src, dst, work, cfg, log):
    """نسخة بقص مختلف من صورة مشهد تاني، بشرط إنها ماتبقاش نفس اللقطة."""
    if not _variant_image(src, dst, cfg, seed=i + 1):
        return False
    return _variety_ok(i, dst, work, cfg, log,
                       "a different crop of another scene's image is")


def _search_query(scene, cfg=None):
    """استعلام البحث: بلا أسماء مقدسة وبلا أشخاص (الاسم في الاستعلام برضه مشكلة)."""
    return depiction.safe_query(scene, cfg)


# ---------- مزودون خارجيون ----------

def try_unsplash(query, out_path, cfg=None, scene=None, log=print, index=None):
    cfg = config.CFG if cfg is None else cfg
    key = cfg.get("unsplash_key")
    if not key:
        return False
    try:
        r = requests.get("https://api.unsplash.com/search/photos",
                         params={"query": query, "per_page": 20, "client_id": key},
                         timeout=30)
        if not r.ok:
            return False
        data = r.json()
        if not data.get("results"):
            return False
        hits = [dict(h, tags=" ".join(str((t or {}).get("title") or "")
                                     for t in (h.get("tags") or [])),
                     title=(h.get("alt_description") or h.get("description") or ""))
                for h in data["results"] if isinstance(h, dict)]
        best = best_stock_photo(hits, scene, query, log=log, index=index)
        if not best:
            log("stock photo scene %s: no Unsplash candidate matched %r - using a neutral image"
                % (index + 1 if isinstance(index, int) else "?", query))
            return False
        img_url = best[1].get("urls", {}).get("regular")
        r2 = requests.get(img_url, timeout=60)
        if r2.ok and len(r2.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r2.content)
            return True
    except Exception:
        pass
    return False


def _stock_scene(scene, query):
    """المشهد اللي بنطابق عليه: المشهد نفسه، أو الاستعلام لو مفيش مشهد."""
    if isinstance(scene, dict) and (scene.get("search_query") or scene.get("image_prompt")):
        return scene
    return {"search_query": str(query or "")}


# الأصول اللي استخدمت في الفيديو الحالي: ممنوع نفس الأصل مرتين في نفس
# البناء (صورة أو مقطع). المفتاح مجلد العمل، فكل بناء عنده مجموعته.
_USED = {}


def _used_for(path):
    key = os.path.dirname(os.path.abspath(str(path or ".")))
    return _USED.setdefault(key, set())


def used_assets(path):
    """الأصول المستخدمة في البناء ده (للتست واللوج)."""
    return set(_used_for(path))


def best_stock_photo(hits, scene, query, log=print, index=None, used=None):
    """أحسن صورة من نتايج البحث، أو None. كل مرشح بيتسجل بسبب قبوله/رفضه.

    المرشح اللي أصله اتستخدم قبل كده في نفس البناء بيترفض: المشهد الواحد
    مابيعيدش نفس الصورة، وده اللي كان بيخلي الفيديو شكله مكرر.
    """
    from autovideo.media import relevance
    scene = _stock_scene(scene, query)
    tag = "scene %s" % (index + 1 if isinstance(index, int) else "?")
    scored = []
    for hit in hits or []:
        if not isinstance(hit, dict):
            continue
        hit_id = str(hit.get("id") or "")
        if used is not None and hit_id and hit_id in used:
            log("stock photo %s: rejected - asset %s already used in this video"
                % (tag, hit_id))
            continue
        tags = hit.get("tags") or ""
        title = " ".join(str(hit.get(k) or "") for k in ("title", "alt", "alt_description"))
        rel = relevance.score(scene, tags, title)
        log("stock photo %s: query=%r tags=%r score=%d%s"
            % (tag, query, str(tags)[:60], rel["score"],
               (" - rejected: " + rel["reject"]) if rel["reject"] else ""))
        if rel["reject"]:
            continue
        url = hit.get("largeImageURL") or hit.get("webformatURL") or hit.get("url")
        if not url:
            continue
        scored.append((rel["score"], hit, url))
    scored.sort(key=lambda x: -x[0])
    return scored[0] if scored else None


def try_pixabay(query, out_path, cfg=None, scene=None, log=print, index=None):
    cfg = config.CFG if cfg is None else cfg
    key = cfg.get("pixabay_key")
    if not key:
        return False
    try:
        r = requests.get("https://pixabay.com/api/",
                         params={"key": key, "q": query, "image_type": "photo", "per_page": 20},
                         timeout=30)
        if not r.ok:
            return False
        data = r.json()
        used = _used_for(out_path)
        best = best_stock_photo(data.get("hits") or [], scene, query, log=log,
                                index=index, used=used)
        if not best:
            if data.get("hits"):
                log("stock photo scene %s: no candidate matched %r - using a neutral image"
                    % (index + 1 if isinstance(index, int) else "?", query))
            return False
        score, hit, img_url = best
        r2 = requests.get(img_url, timeout=60)
        if r2.ok and len(r2.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r2.content)
            if hit.get("id"):
                used.add(str(hit.get("id")))
            log("stock photo accepted: query=%r tags=%r score=%d"
                % (query, str(hit.get("tags") or "")[:60], score))
            return True
    except Exception:
        pass
    return False


# ---------- لقطات AI ----------

def ai_shots(i, scene, work=None, cfg=None, style=None, cf_image_fn=None, anchor=None,
             prompt=None):
    """لقطات متعددة للمشهد (حوالي واحدة كل ai_shot_len ثانية، بحد أقصى 8).

    بيقف بدري لو لقطتين ورا بعض فشلوا (حصة خلصت مثلاً). الصورة اللي تطلع
    تكرار لصورة مشهد تاني بتترفض، والمحاولة التانية بتطلب تركيبة مختلفة.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if cf_image_fn is None:
        return False
    base = prompt or prompt_for(scene, style or style_for(cfg=cfg), anchor)
    # صورة واحدة لكل مشهد: كان بيتولد لحد 8 لقطات والمشهد بيرسم أول واحدة بس
    n = 1
    names = [os.path.join(work, "%d%s.jpg" % (i, l)) for l in SHOT_LETTERS]
    for p in names:
        try:
            os.remove(p)
        except OSError:
            pass
    good, fails = [], 0
    for k in range(n):
        ok = False
        for attempt in (1, 2):
            ask = base + SHOT_SUFFIX[k]
            if attempt == 2:
                ask += ", alternative composition, different framing"
            if cf_image_fn(ask, names[k]) and img_ok(names[k]) and _variety_ok(
                    i, names[k], work, cfg, print,
                    "the model returned an image that is"):
                ok = True
                print("Valid image saved (Cloudflare): %s | prompt: %s"
                      % (names[k], ask), flush=True)
                scene["image_source"] = "cloudflare"
                break
        if ok:
            good.append(names[k])
            fails = 0
        else:
            print("Scene %d: AI shot %d failed" % (i + 1, k + 1))
            try:
                os.remove(names[k])
            except OSError:
                pass
            fails += 1
            if fails >= 2 and good:
                print("Scene %d: stopping shots early after 2 failures" % (i + 1))
                break
    if not good:
        return False
    if names[0] not in good:
        os.replace(good[0], names[0])
    return True


def ai_image(i, scene, work=None, cfg=None, style=None, cf_image_fn=None, anchor=None,
             prompt=None):
    """صورة AI واحدة: Cloudflare الأول، وبعده Pollinations حسب image_fallback.

    none (افتراضي): مفيش بديل، المشهد يفشل. pollinations: زي ما هي (اختبار).
    crop: نقص شريط اللوجو بتاعهم قبل الاستخدام.

    صورة تطلع تكرار لصورة مشهد تاني مش بتتحط في مكانها: بنعيد ببذرة وبرومبت
    مختلفين، ولو لسه، المشهد يفشل ويروح للبديل اللي بعده (مشهد بيتكرر في
    الفيديو أسوأ من مشهد من غير صورة).
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    from PIL import Image
    path = os.path.join(work, "%d.jpg" % i)
    prompt = prompt or prompt_for(scene, style or style_for(cfg=cfg), anchor)
    vw, vh = video_size(cfg)

    if cf_image_fn is not None and cf_image_fn(prompt, path):
        if _variety_ok(i, path, work, cfg, print,
                       "Cloudflare returned an image that is"):
            print("Valid image saved (Cloudflare): %s | prompt: %s" % (path, prompt),
                  flush=True)
            scene["image_source"] = "cloudflare"
            return path
        # الصورة مكررة: بنشيلها وبنكمل للبديل بدل ما المشهد ياخدها
        try:
            os.remove(path)
        except OSError:
            pass

    mode = fallback_mode(cfg)
    if mode == "none":
        print("Image scene %d: Cloudflare failed and image_fallback=none" % (i + 1),
              flush=True)
        raise RuntimeError("مفيش صورة للمشهد %d: Cloudflare فشل و image_fallback=none "
                           "(زوّد توكن CF أو غيّر image_fallback)" % (i + 1))
    if mode == "crop":
        print("Image scene %d: falling back to Pollinations, cropping the bottom %d%% "
              "(their logo) before use" % (i + 1, int(FALLBACK_CROP * 100)), flush=True)
    else:
        print("Image scene %d: falling back to Pollinations as is (test mode)"
              % (i + 1), flush=True)
    # إعادة المحاولة على المزود البديل: كل محاولة ببذرة جديدة وبتغيير بسيط في
    # البرومبت، لأن نفس الرابط بنفس البذرة بيرجع نفس الفشل.
    try:
        retries = int(cfg.get("image_fallback_retries", 2))
    except (TypeError, ValueError):
        retries = 2
    attempts = max(1, retries + 1)
    try:
        backoff = float(cfg.get("image_retry_sleep", 5) or 5)
    except (TypeError, ValueError):
        backoff = 5.0
    deadline = time.time() + IMAGE_DEADLINE
    for attempt in range(1, attempts + 1):
        if time.time() > deadline:
            print("Image scene %d: deadline %ds reached, giving up"
                  % (i + 1, IMAGE_DEADLINE), flush=True)
            break
        if not _poll_slot_wait(lambda m: print(m, flush=True)):
            break
        seed = random.randint(1, 9999999)
        if attempt == 1:
            ask = prompt
        else:
            pick = 1 + (attempt % max(1, len(SHOT_SUFFIX) - 1))
            ask = prompt + (SHOT_SUFFIX[pick] or ", different angle") + \
                ", variation %d" % attempt
        url = ("https://image.pollinations.ai/prompt/%s?width=%d&height=%d&nologo=true&seed=%d"
               % (urllib.parse.quote(ask), vw, vh, seed))
        try:
            r = requests.get(url, timeout=IMAGE_TIMEOUT)
            if r.status_code in (429, 402, 503):
                wait = _retry_after(r, backoff)
                _poll_hit(wait)
                print("Pollinations attempt %d/%d (seed %d): limit %d%s"
                      % (attempt, attempts, seed, r.status_code,
                         ", retrying in %.0fs (Retry-After)" % wait
                         if attempt < attempts else ""),
                      flush=True)
                if attempt < attempts:
                    if not _poll_wait(wait, lambda m: print(m, flush=True)):
                        break
                continue
            if not r.ok:
                raise ValueError("HTTP %d" % r.status_code)
            with Image.open(BytesIO(r.content)) as im:
                im.verify()
            with Image.open(BytesIO(r.content)) as im:
                im.load()
                if im.width < 640 or im.height < 360:
                    raise ValueError("image too small: %s" % (im.size,))
                out = BytesIO()
                rgb = im.convert("RGB")
                if mode == "crop":
                    # الشريط اللي تحت فيه لوجو Pollinations: يتقص قبل أي استخدام
                    keep = max(1, int(rgb.height * (1.0 - FALLBACK_CROP)))
                    rgb = _cover(rgb.crop((0, 0, rgb.width, keep)), vw, vh)
                rgb.save(out, format="JPEG", quality=92)
            data = out.getvalue()
            if len(data) < 5000:
                raise ValueError("image file too small")
            # بنكتب في ملف مؤقت الأول: صورة مكررة مش بتوصل لمكان المشهد أبدًا
            tmp = path + ".tmp.jpg"
            with open(tmp, "wb") as w:
                w.write(data)
            if not _variety_ok(i, tmp, work, cfg, print,
                               "Pollinations returned an image that is"):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                print("Image scene %d: retrying with a new seed and a different prompt"
                      % (i + 1), flush=True)
                continue
            os.replace(tmp, path)
            print("Valid image saved: %s | prompt: %s (attempt %d/%d, seed %d)"
                  % (path, prompt, attempt, attempts, seed), flush=True)
            # بيتسجل على المشهد عشان فحص العلامة المائية يعرف إن الصورة مش من CF
            scene["fallback_image"] = mode
            scene["image_source"] = "pollinations"
            return path
        except Exception as e:
            print("Pollinations attempt %d/%d (seed %d) failed: %s"
                  % (attempt, attempts, seed, e), flush=True)
            if attempt < attempts:
                time.sleep(backoff)

    # النسخ الحرفي لصورة المشهد اللي قبله وقف: ده اللي كان بيخلي نفس الصورة
    # تظهر خمس مرات. بدله قص مختلف، وبس لما المشهد فعلاً ممنوع يقع.
    if mode != "none" and cfg.get("allow_media_reuse", False):
        if reuse_neighbour(i, work, cfg):
            scene["image_source"] = "reused"
            return path
    raise RuntimeError("فشل توليد الصور: مفيش صورة جديدة للمشهد %d (المزوّد فشل، "
                       "ونسخ صورة مشهد تاني ممنوع لأنه بيكرر الفيديو)" % (i + 1))


# ---------- صورة محايدة: لما مفيش مرشح مطابق ----------

# تدرّجات الصورة الاحتياطية: مشهد مالوش صورة خالص بياخد تدرّج مختلف،
# عشان الصفحة اللي مافيهاش موضوع ماتطلعش هي هي في كل مشهد.
BACKDROP_PALETTES = (
    ((26, 34, 52), (198, 152, 98)),     # ليل ورمال
    ((18, 28, 40), (120, 96, 64)),      # ليل غامق وطين
    ((40, 32, 26), (176, 148, 110)),    # حجر دافي
    ((22, 30, 30), (96, 120, 110)),     # أخضر باهت
    ((34, 26, 34), (150, 120, 140)),    # بنفسجي هادي
)


def plain_backdrop(path, cfg=None, index=0):
    """آخر حل: تدرّج هادي بلون القناة. مافيهوش موضوع، فمافيهوش غلط.

    ده اللي يضمن إن المشهد **مايفشلش أبدًا** لما كل المزوّدين يقعوا: الصورة
    فاضية من الموضوع، بس الفيديو بينشر. شكلها بيتغير من مشهد للتاني (لون
    ومنحدر)، عشان مايبقاش نفس الإطار مكرر.
    """
    from PIL import Image
    cfg = config.CFG if cfg is None else cfg
    vw, vh = video_size(cfg)
    top, bottom = BACKDROP_PALETTES[int(index) % len(BACKDROP_PALETTES)]
    rows = 6
    shift = 0.17 * (int(index) % 5)
    strip = Image.new("RGB", (1, rows))
    for y in range(rows):
        t = (y / float(rows - 1) + shift) % 1.0
        strip.putpixel((0, y), tuple(int(top[c] + (bottom[c] - top[c]) * t)
                                     for c in range(3)))
    im = strip.resize((vw, vh))
    im.save(path, format="JPEG", quality=92)
    return path


def neutral_image(i, scene=None, work=None, cfg=None, style=None, cf_image_fn=None,
                  log=print):
    """صورة محايدة للمكان بدل نتيجة مش مطابقة للمشهد.

    الأول برومبت «مكان فقط» من غير أي موضوع، ولو المزودين واقعين: تدرّج.
    بيرجع المسار أو None.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    from autovideo.media import relevance
    prompt = relevance.neutral_prompt(cfg)
    path = os.path.join(work, "%d.jpg" % i)
    log("scene %d: neutral image (%s)" % (i + 1, prompt))
    neutral_scene = {"image_prompt": prompt, "search_query": ""}
    try:
        ai_image(i, neutral_scene, work, cfg, style, cf_image_fn)
        if isinstance(scene, dict):
            scene["image_source"] = "neutral"
        return path
    except Exception as e:
        log("scene %d: neutral generation failed (%s) - drawing a plain backdrop"
            % (i + 1, repr(e)[:80]))
    try:
        plain_backdrop(path, cfg, index=i)
        if isinstance(scene, dict):
            scene["image_source"] = "backdrop"
            scene["fallback_image"] = "backdrop"
        return path
    except Exception as e:
        log("scene %d: plain backdrop failed: %s" % (i + 1, repr(e)[:80]))
        return None


# ---------- اختيار مصدر المشهد ----------

def _stock_photo(i, scene, work, cfg, query, providers, log):
    """صورة ستوك حقيقية بدل صورة AI مكررة: مزود تاني بيدي لقطة مختلفة.

    الخيار ده بيشتغل بس لما Cloudflare وPollinations يفشلوا، وبيتقفل بـ
    image_stock_fallback=false. من غير مفاتيح Pixabay/Unsplash بيرجع False.
    """
    if not cfg.get("image_stock_fallback", True):
        return False
    path = os.path.join(work, "%d.jpg" % i)
    commons = providers.get("commons_photo")
    if commons is not None:
        try:
            if (commons(query, path) and img_ok(path)
                    and _variety_ok(i, path, work, cfg, log, "the Commons photo is")):
                print("✅ Scene %d: using a Wikimedia Commons image" % (i + 1),
                      flush=True)
                scene["image_source"] = "stock"
                return True
        except Exception as e:
            log("scene %d: Commons photo failed: %r" % (i + 1, e))
    for name, fn in (("Pixabay", try_pixabay), ("Unsplash", try_unsplash)):
        try:
            if (fn(query, path, cfg, scene=scene, index=i, log=log)
                    and img_ok(path)
                    and _variety_ok(i, path, work, cfg, log,
                                    "the %s photo is" % name)):
                print("✅ Scene %d: using a %s image" % (i + 1, name), flush=True)
                scene["image_source"] = "stock"
                return True
        except Exception as e:
            log("scene %d: %s photo failed: %r" % (i + 1, name, e))
    return False


def _ready_image(i, scene, work, cfg, log):
    """صورة جاهزة من المجلد الثابت، بشرط إنها ماتكونش اتستخدمت في الفيديو."""
    if not pending_images.use(i, work, cfg, log=log):
        return False
    path = os.path.join(work, "%d.jpg" % i)
    if _variety_ok(i, path, work, cfg, log, "the ready image is"):
        scene["image_source"] = "pending"
        return True
    # نفس الصورة الجاهزة اتستخدمت قبل كده: قص مختلف بدل تكرارها زي ما هي
    if _distinct_crop(i, path, path, work, cfg, log):
        scene["image_source"] = "pending"
        scene["fallback_image"] = "crop"
        return True
    return False

def make_image(i, scene, work=None, cfg=None, job_style=None, providers=None):
    """يجهّز ميديا المشهد: مقطع ستوك لو نوعه مسموح، وإلا صورة مولّدة.

    بيرجع "video" أو "image"، وبيطبع سطر واحد لكل مشهد باللي حصل وليه.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    providers = providers or {}
    log = lambda m: print(m, flush=True)
    from autovideo.media import stock_pick
    cf = providers.get("cf_image")
    anchor = providers.get("anchor")
    style = style_for(job_style, cfg)
    query = _search_query(scene)
    src_video = os.path.join(work, "%d_src.mp4" % i)
    try:
        os.remove(src_video)
    except OSError:
        pass

    def _still(reason):
        print("Scene %d media: still (%s)" % (i + 1, reason), flush=True)
        return "image"

    vid = None
    why = "stock video off"
    sv = providers.get("stock_video")
    if sv is not None:
        if not cfg.get("ai_first", True):
            # المسار القديم بياخد (query, out) بس حسب عقد المزودين
            vid = sv(query, src_video)
            why = "legacy stock-first path"
        elif cfg.get("stock_video", True):
            ok, why = stock_pick.video_ok(scene)
            if ok:
                # طول المشهد لسه مش معروف قبل الصوت، فبنقدّره من عدد كلمات التعليق
                est = max(3.0, len(str(scene.get("narration") or "").split()) / 2.25)
                vid = sv(query, src_video, used=providers.get("used_stock"),
                         min_secs=est, scene=scene, index=i)
                if not vid:
                    why = "no clip passed the checks (%s)" % why
    if vid:
        try:
            os.remove(os.path.join(work, "%d.jpg" % i))
        except OSError:
            pass
        print("Scene %d media: stock clip (%s)" % (i + 1, why), flush=True)
        scene["image_source"] = "stock-video"
        return "video"

    if cfg.get("ai_first", True):
        # برومبت قريب من برومبت مشهد تاني = صورة متكررة، فالزاوية بتتغير قبل الطلب
        prompt = diversify_prompt(i, prompt_for(scene, style, anchor, cfg), work)
        log_prompt(i, prompt, work, log=lambda m: print(m, flush=True))
        try:
            if ai_shots(i, scene, work, cfg, style, cf, anchor=anchor, prompt=prompt):
                print("✅ Scene %d: AI shots (Cloudflare)" % (i + 1))
                return _still(why)
        except Exception as e:
            print("AI shots failed, falling back:", repr(e)[:80])
        try:
            ai_image(i, scene, work, cfg, style, cf, anchor=anchor, prompt=prompt)
        except Exception:
            # Cloudflare وPollinations وقعوا: صورة ستوك حقيقية، وبعدها الصور الجاهزة
            if _stock_photo(i, scene, work, cfg, query, providers, log):
                return _still("stock photo (both AI providers failed)")
            if _ready_image(i, scene, work, cfg, log):
                return _still("ready image from the pending folder")
            # ميديا مشهد جار بقص/حركة مختلفة (اختيار صريح، مقفول افتراضيًا)
            if reuse_neighbour(i, work, cfg):
                return _still("reused a neighbour's media")
            # آخر حلقة: تدرّج بلون المشهد. المشهد مايفشلش عشان صورة مكررة
            # أحسن من فيديو ماينشرش، والتكرار بقى تحذير في الفحص مش فشل.
            path = os.path.join(work, "%d.jpg" % i)
            try:
                plain_backdrop(path, cfg, index=i)
                scene["image_source"] = "backdrop"
                scene["fallback_image"] = "backdrop"
                print("Scene %d media: every provider failed - plain backdrop, "
                      "publishing anyway" % (i + 1), flush=True)
                return _still("plain backdrop (every provider failed)")
            except Exception:
                raise
        return _still(why)

    photo = None
    if providers.get("commons_photo"):
        photo = providers["commons_photo"](query, os.path.join(work, "%d.jpg" % i))
    if not photo and try_pixabay(query, os.path.join(work, "%d.jpg" % i), cfg,
                                 scene=scene, index=i,
                                 log=lambda m: print(m, flush=True)):
        print("✅ Scene %d: using Pixabay image" % (i + 1))
        return _still(why)
    if not photo and try_unsplash(query, os.path.join(work, "%d.jpg" % i), cfg,
                                  scene=scene, index=i,
                                  log=lambda m: print(m, flush=True)):
        print("✅ Scene %d: using Unsplash image" % (i + 1))
        return _still(why)
    if not photo:
        log_prompt(i, prompt_for(scene, style, anchor, cfg), work,
                   log=lambda m: print(m, flush=True))
        try:
            ai_image(i, scene, work, cfg, style, cf)
        except Exception as e:
            if not vid and reuse_neighbour(i, work, cfg):
                return _still("reused a neighbour's media")
            if not vid:
                # ستوك مرفوض + AI واقع: صور جاهزة، وبعدها صورة محايدة
                print("Scene %d: no matching stock and no AI image (%s)"
                      % (i + 1, repr(e)[:60]), flush=True)
                if pending_images.use(i, work, cfg, log=log):
                    return _still("ready image from the pending folder")
                if neutral_image(i, scene, work, cfg, style, cf,
                                 log=lambda m: print(m, flush=True)):
                    return _still("neutral image")
                raise
            print("AI image failed, scene %d continues with stock video only: %s"
                  % (i + 1, repr(e)[:60]))
    return _still(why)
