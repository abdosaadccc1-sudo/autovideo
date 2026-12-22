"""صور الغلاف: العنوان، الشرائط، والخلفية، مع تصميم احتياطي.

الرسم كله في thumb_pro.py (منقول حرفياً). الملف ده بيحوّل بيانات المهمة
لشكل الرسم، وبيجرّب التصميم المولّد الأول وبعده التصميم الاحتياطي.
"""
import os
import re
import subprocess

from autovideo import config
from autovideo.media import thumb_pro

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


def panel_thumbnail(job, platform="youtube", out_path=None, work=None):
    """التصميم الاحتياطي: بانل + صناديق + شريط فيلم."""
    work = work or config.WORK
    out = out_path or os.path.join(
        work, "thumb.jpg" if platform == "youtube" else "thumb_fb.jpg")
    title, hook = thumb_split(job)
    frames = scene_frames(work=work)
    scene = None
    for c in (os.path.join(work, "thumb_bg.jpg"), os.path.join(work, "0.jpg")):
        if os.path.exists(c) and os.path.getsize(c) > 5000:
            scene = c
            break
    if scene is None and frames:
        scene = frames[0]
    thumb_pro.make_thumbnail(title, hook, None, out, frames=frames,
                             platform=platform, owl_scene=scene)
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("thumb_pro produced no file")
    return out


def art_thumbnail(job, art_path, platform="youtube", out_path=None, work=None):
    """تصميم مبني على صورة مولّدة (الصورة بتيجي من برّه)."""
    work = work or config.WORK
    out = out_path or os.path.join(
        work, "thumb.jpg" if platform == "youtube" else "thumb_fb.jpg")
    thumb_pro.art_thumbnail(art_path, thumb_title(job), out, platform=platform)
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("thumb_pro produced no file")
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
