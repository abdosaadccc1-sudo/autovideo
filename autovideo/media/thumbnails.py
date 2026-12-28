"""صور الغلاف: العنوان، والخلفية، وقالب ثابت لكل الفيديوهات.

الرسم كله في cover.py (قالب واحد: شارة القناة + شريط + نص كبير، والألوان
بتتغيّر مع مزاج القصة). الملف ده بيحوّل بيانات المهمة لشكل الرسم، وبيختار
الصورة اللي تخدم موضوع القصة، وبعدها التصميم الاحتياطي.

قواعد المستخدم (٢٧ ديسمبر ٢٠٢٦): الغلاف صورة متصممة منفصلة مش فريم من
الفيديو، الشكل (band) والخط والمكان ثابتين، والصورة والنص والألوان بيتغيّروا
مع القصة.
"""
import os
import re
import subprocess

from autovideo import config
from autovideo.media import cover, thumb_pro

OUTFIT_TABLE = [
    (("space", "planet", "galaxy", "astronaut", "moon", "mars",
      "فضاء", "كوكب", "نجوم", "مجرة", "القمر", "المريخ"),
     "wearing a white astronaut suit with the helmet held in one hand"),
    (("history", "ancient", "pharaoh", "empire", "medieval",
      "تاريخ", "فرعون", "حضارة", "حرب", "قديم", "إمبراطورية"),
     "wearing a brown vintage jacket and an old explorer hat"),
    (("science", "experiment", "chemistry", "physics", "biology", "laboratory",
      "علم", "تجرب", "كيمياء", "فيزياء", "مختبر"),
     "wearing a white lab coat and safety goggles"),
    (("sport", "football", "soccer", "olympic", "athlete",
      "رياضة", "كرة", "لاعب", "أولمبي"),
     "wearing a sporty red jersey and a headband"),
    (("cooking", "recipe", "kitchen", "chef", "cuisine",
      "طبخ", "وصفة", "مطبخ", "طعام", "أكلة"),
     "wearing a chef hat and a white apron"),
]

DEFAULT_OUTFIT = "wearing a blue short-sleeve shirt and a small beige safari hat"

# مزاج القصة -> ألوان الغلاف. الشكل مايتغيّرش.
MOOD_TABLE = [
    (("ليل", "ليلة", "نجوم", "نجم", "قمر", "ظلام", "فجر", "سحر", "night", "star", "moon", "dark"),
     "night"),
    (("بحر", "محيط", "موج", "سفينة", "نهر", "sea", "ocean", "wave", "ship", "river"),
     "sea"),
    (("صحراء", "رمال", "شمس", "غروب", "نار", "جحيم", "desert", "sand", "sun", "sunset", "fire"),
     "warm"),
]

# كلمات الموضوع اللي بترجّح صورة مشهد على غيرها.
TOPIC_HINTS = [
    ("كهف", "cave", "cavern"),
    ("بحر", "محيط", "موج", "سفينة", "sea", "ocean", "wave", "ship"),
    ("صحراء", "رمال", "desert", "sand"),
    ("مدينة", "قصر", "بيوت", "city", "palace", "castle"),
    ("جبل", "جبال", "mountain", "cliff"),
    ("ليل", "نجوم", "قمر", "night", "star", "moon"),
    ("نور", "ضوء", "شمس", "light", "sun", "glow"),
]


def outfit_for(text):
    """ملابس الشخصية حسب الموضوع (نفس الجدول القديم)."""
    t = str(text or "").lower()
    for keys, outfit in OUTFIT_TABLE:
        if any(k in t for k in keys):
            return outfit
    return DEFAULT_OUTFIT


def thumb_split(job):
    """thumb_text -> (سطر أصفر، جملة خضراء) للتصميم الاحتياطي."""
    raw = job.get("thumb_text") or job.get("title") or job.get("topic", "")
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(raw))
    t = re.sub(r"[:|\-–—،,.!؟?\"']", " ", t)
    w = t.split()[:7] or str(job.get("topic", "")).split()[:5]
    if len(w) >= 4:
        return " ".join(w[:-2]), " ".join(w[-2:])
    if len(w) == 3:
        return " ".join(w[:2]), w[2]
    if len(w) == 2:
        return w[0], w[1]
    return (w[0] if w else "فيديو جديد"), "شاهد الآن"


def thumb_title(job):
    """سطر الغلاف الكبير: thumb_text لو فيه 3 كلمات، وإلا العنوان."""
    tt = str(job.get("thumb_text") or "").strip()
    raw = tt if len(tt.split()) >= 3 else (job.get("title") or tt or job.get("topic", ""))
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(raw))
    t = re.sub(r"[:|\-–—،,.\"'«»]", " ", t)
    return " ".join(t.split()[:9]) or str(job.get("topic", ""))


def cover_lines(job):
    """سطرين لنص الغلاف: أول جزء من العنوان قبل أي فاصل، وبحد أقصى ٤ كلمات."""
    raw = str(job.get("thumb_text") or job.get("title") or job.get("topic", ""))
    head = re.split(r"\.\.|…|\||:|—|–|،|,", raw)[0]
    head = re.sub(r"[\(\[].*?[\)\]]", " ", head)
    head = re.sub(r"[\"'«»]", " ", head)
    return cover.split_lines(" ".join(head.split()), max_words=4)


def mood_for(job):
    """مزاج القصة من العنوان -> اسم باليت في cover.py.

    العنوان هو اللي المستخدم شايفه، ووصف المشاهد بيلخبط (مشهد ليل واحد في
    قصة نهارية يقلب الغلاف أزرق)، فبنعتمد على العنوان وبعد كده gold.
    """
    head = " ".join([str(job.get("title") or ""), str(job.get("thumb_text") or ""),
                     str(job.get("topic") or "")]).lower()
    for keys, mood in MOOD_TABLE:
        if any(k in head for k in keys):
            return mood
    return "gold"


def scene_frames(n=4, work=None):
    """لقطات من مشاهد الفيديو الحالية (صور أو أول فريم من الفيديو)."""
    work = work or config.WORK
    cands = []
    for i in range(0, 80):
        jp, vp = os.path.join(work, "%d.jpg" % i), os.path.join(work, "%d.mp4" % i)
        if os.path.exists(jp) and os.path.getsize(jp) > 2000:
            cands.append(("img", jp))
        elif os.path.exists(vp):
            cands.append(("vid", vp))
    if not cands:
        return []
    if len(cands) > n:
        step = (len(cands) - 1) / (n - 1)
        cands = [cands[round(k * step)] for k in range(n)]
    frames = []
    for k, (kind, path) in enumerate(cands):
        if kind == "img":
            frames.append(path)
            continue
        fr = os.path.join(work, "thumb_fr%d.jpg" % k)
        for ss in ("1", "0"):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-ss", ss,
                            "-i", path, "-frames:v", "1", "-q:v", "2", fr])
            if os.path.exists(fr) and os.path.getsize(fr) > 2000:
                frames.append(fr)
                break
    return frames


def scene_prompt(job, index):
    """وصف المشهد رقم index لو المهمة فيها scenes (عشان نعرف الصورة بتاعة إيه)."""
    scenes = job.get("scenes") or []
    if 0 <= index < len(scenes) and isinstance(scenes[index], dict):
        sc = scenes[index]
        return " ".join(str(sc.get(k) or "") for k in ("image_prompt", "chapter", "narration"))
    return ""


MOOD_HUE = {"gold": 40.0, "warm": 20.0, "night": 230.0, "sea": 200.0}


def _hsv_profile(path):
    """(hue بالدرجات، تشبع، إضاءة) لصورة — عيّنة 32x32 كفاية للاختيار."""
    import colorsys
    import math
    from PIL import Image
    im = Image.open(path).convert("RGB").resize((32, 32))
    px = list(im.getdata())
    hx = hy = s_sum = v_sum = 0.0
    for r, g, b in px:
        h, sat, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        a = 2 * math.pi * h
        hx += math.cos(a) * sat
        hy += math.sin(a) * sat
        s_sum += sat
        v_sum += val
    n = float(len(px))
    hue = (math.atan2(hy / n, hx / n) % (2 * math.pi)) * 180.0 / math.pi if (hx or hy) else 0.0
    return hue, s_sum / n, v_sum / n


def _hue_dist(a, b):
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def best_scene(job=None, work=None):
    """أنسب صورة مشهد: تخدم موضوع القصة، ودرجة لونها تخدم مزاجها.

    الفيديو بيبدأ بمشهد غامق، فاختيار أول صورة على العميان بيدي غلاف أسود.
    """
    work = work or config.WORK
    job = job or {}
    scenes = job.get("scenes") or []
    head = " ".join([str(job.get("title") or ""),
                     str(job.get("thumb_text") or ""),
                     str(job.get("topic") or "")]).lower()
    prompts = [scene_prompt(job, i).lower() for i in range(len(scenes))]
    pool = head + " " + " ".join(prompts)
    hints = [k for group in TOPIC_HINTS for k in group if k in pool]
    want_hue = MOOD_HUE.get(mood_for(job), 40.0)
    cands = [(os.path.join(work, "thumb_bg.jpg"), "")]
    for i in range(0, 80):
        c = os.path.join(work, "%d.jpg" % i)
        if os.path.exists(c) and os.path.getsize(c) > 5000:
            cands.append((c, scene_prompt(job, i)))
    best, best_score = None, -1.0
    for c, prompt in cands:
        if not os.path.exists(c) or os.path.getsize(c) < 5000:
            continue
        try:
            hue, sat, val = _hsv_profile(c)
        except Exception:
            continue
        score = 0.55 * val * 255 + 0.25 * sat * 255
        score += 55.0 * max(0.0, 1.0 - _hue_dist(hue, want_hue) / 180.0)
        low = str(prompt).lower()
        hits = sum(1 for h in hints if h in low)
        score += 12.0 * min(2, hits)     # المشهد اللي بيخص الموضوع بيكسب
        if score > best_score:
            best, best_score = c, score
    return best


def generate_thumb_bg(topic, cfg=None, work=None, log=print):
    """يولّد خلفية غلاف مخصصة للموضوع عبر Cloudflare؛ الفشل يرجع للقطات الفيديو."""
    cfg = config.CFG if cfg is None else cfg
    work = work or config.WORK
    # لا نستهلك أي طلب صور لو إعدادات Cloudflare غير متاحة.
    has_provider = bool(
        cfg.get("cf_pool") or
        (cfg.get("cf_ai_token") and cfg.get("cf_account")) or
        (cfg.get("cf_token") and cfg.get("cf_account"))
    )
    if not has_provider:
        log("THUMB-AI: no Cloudflare image credentials; using local scene fallback")
        return None
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, "thumb_bg.jpg")
    prompt = (
        "Create a premium cinematic YouTube thumbnail BACKGROUND about: %s. "
        "Show the single most recognizable visual idea of this exact topic, "
        "with a strong clear focal subject, rich but tasteful colors, dramatic "
        "professional lighting, layered depth, and a clean uncluttered composition. "
        "Reserve readable negative space on the left third for a large Arabic title "
        "that will be added later. No text, no letters, no numbers, no logos, "
        "no watermark, no borders. Wide 16:9 landscape, polished editorial "
        "illustration, crisp details, suitable for a trusted educational channel."
    ) % str(topic or "educational story")
    try:
        from autovideo.media import cf_image
        ok = cf_image.generate(prompt, out, 1280, 720, cfg, None, log=log)
        if not ok or not os.path.isfile(out) or os.path.getsize(out) < 8000:
            raise RuntimeError("Cloudflare returned no usable thumbnail background")
        from PIL import Image
        with Image.open(out) as im:
            im.verify()
        log("THUMB-AI: generated topic background")
        return out
    except Exception as e:
        try:
            if os.path.exists(out):
                os.remove(out)
        except OSError:
            pass
        log("THUMB-AI: failed; using local scene fallback (%s)" % str(e)[:140])
        return None


def panel_thumbnail(job, platform="youtube", out_path=None, work=None):
    """التصميم الاحتياطي: صورة مشهد من الفيديو + قالب الغلاف الثابت."""
    work = work or config.WORK
    out = out_path or os.path.join(
        work, "thumb.jpg" if platform == "youtube" else "thumb_fb.jpg")
    scene = best_scene(job, work)
    cover.make_cover(scene, cover_lines(job), out, platform=platform, mood=mood_for(job))
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("cover produced no file")
    return out


def art_thumbnail(job, art_path, platform="youtube", out_path=None, work=None):
    """تصميم مبني على صورة مولّدة أو مشهد رسم متحرك — نفس القالب."""
    work = work or config.WORK
    out = out_path or os.path.join(
        work, "thumb.jpg" if platform == "youtube" else "thumb_fb.jpg")
    cover.make_cover(art_path, cover_lines(job), out, platform=platform, mood=mood_for(job))
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("cover produced no file")
    return out


def make_thumb(job, platform="youtube", out_path=None, work=None, art_fn=None):
    """يجرّب التصميم المولّد (لو فيه art_fn) وبعده التصميم الاحتياطي."""
    steps = []
    if art_fn is not None:
        steps.append(lambda: art_thumbnail(job, art_fn(job), platform, out_path, work))
    steps.append(lambda: panel_thumbnail(job, platform, out_path, work))
    for step in steps:
        try:
            return step()
        except Exception as e:
            print("Thumb step failed, trying next:", repr(e)[:100])
    raise RuntimeError("كل طرق الغلاف فشلت")


def make_thumb_fb(job, out_path=None, work=None, art_fn=None):
    """صورة فيسبوك (1200x630). بترجع None لو فشلت."""
    try:
        return make_thumb(job, "facebook", out_path, work, art_fn)
    except Exception as e:
        print("FB thumb failed:", repr(e)[:100])
        return None
