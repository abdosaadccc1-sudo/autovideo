"""state.json: المهمة الحالية وأعلام المشاهد ونتائج الرفع.

بيتحفظ ذرياً (ملف مؤقت ثم os.replace) عشان قطع الكهربا أو قتل Termux ما
يسيبش ملف نصه مكتوب. وreconcile بيطابق الأعلام مع الملفات الفعلية.
"""
import json
import os
import threading

from autovideo import config
from autovideo.errors import PermanentError
from autovideo.media.video import duration_or_zero as _dur

STATE_FILE = os.path.join(config.BASE, "state.json")

_LOCK = threading.Lock()

MIN_CLIP_BYTES = 10000
MIN_IMAGE_BYTES = 1000


def _atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load(path=None):
    """state.json كـ dict. بيرجع حالة فاضية لو الملف مش موجود."""
    path = path or STATE_FILE
    if not os.path.exists(path):
        return {"used_topics": [], "job": None}
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (ValueError, OSError) as e:
        raise PermanentError("state.json تالف؛ تم الحفاظ على الملف دون تغييره: " + str(e))
    if not isinstance(st, dict) or not isinstance(st.get("used_topics", []), list):
        raise PermanentError("state.json بنيته غير صالحة")
    if st.get("job") is not None and not isinstance(st.get("job"), dict):
        raise PermanentError("بيانات المهمة داخل state.json غير صالحة")
    return st


def save(st, path=None):
    with _LOCK:
        _atomic_write(path or STATE_FILE, st)


def empty():
    """حالة جديدة، زي اللي panel.reset_state بيكتبها (بتحافظ على used_topics)."""
    return {"used_topics": [], "job": None}


def is_incomplete(job):
    """المهمة دي لسه محتاجة تشغيل تاني؟ (نفس شروط زر البدء في اللوحة)."""
    if not job:
        return False
    if not job.get("uploaded"):
        return True
    if job.get("history_pending"):
        return True
    if any(job.get(k) for k in (
            "yt_upload_uncertain", "fb_upload_uncertain", "tiktok_upload_uncertain",
            "ig_publish_uncertain", "ig_upload_uncertain", "drive_cleanup_pending")):
        return True
    return False


def has_uncertain_upload(job):
    return any(job.get(k) for k in (
        "yt_upload_uncertain", "fb_upload_uncertain", "tiktok_upload_uncertain",
        "ig_publish_uncertain"))


def platform_complete(job, required):
    """كل منصة مطلوبة ليها معرّف منشور؟"""
    return (
        (not required.get("yt") or bool(job.get("video_id"))) and
        (not required.get("fb") or bool(job.get("fb_video_id"))) and
        (not required.get("tt") or bool(job.get("tiktok_done"))) and
        (not required.get("ig") or bool(job.get("ig_media_id")))
    )


# ---------- مطابقة الحالة مع الملفات ----------

def _good_image(path):
    """صورة موجودة وممكن تفتح. من غير أي حكم على المحتوى."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < MIN_IMAGE_BYTES:
            return False
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            return im.width >= 320 and im.height >= 180
    except Exception:
        return False


def valid_clip(path, want_dur=None):
    """كليب موجود، مش صغير، وطوله قريب من المطلوب.

    لو مقدرناش نقيس المدة بنرجّع True: أحسن نسيب ملف مش متأكدين منه
    بدل ما نمسحه ونعيد التوليد.
    """
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < MIN_CLIP_BYTES:
            return False
        d = _dur(path)
        if d <= 0:
            return True
        if want_dur and d < float(want_dur) * 0.5:
            return False
        return True
    except Exception:
        return False


def _audio_ok(p):
    try:
        return os.path.isfile(p) and os.path.getsize(p) > 1000 and _dur(p) > 0.5
    except Exception:
        return False


def reconcile(job, work, final_path=None, log=print):
    """يطابق أعلام المشاهد في job مع الملفات اللي في work.

    الفحص متسامح عن قصد: بيكشف الناقص والتالف بس، ومش بيحكم على الجودة.
    بيرجع عدد الأعلام اللي اتصلحت.
    """
    if not job:
        return 0
    fixed = 0
    for i, sc in enumerate(job.get("scenes", [])):
        img_ok = _good_image("%s/%d.jpg" % (work, i))
        aud_ok = _audio_ok("%s/%d.mp3" % (work, i))
        # مشهد الستوك مالوش صورة، فالمقطع بيتحسب من مصدره مش من الصورة -
        # غير كده كل تشغيل جديد كان بيمسح مقاطع الستوك السليمة.
        src_ok = os.path.exists("%s/%d_src.mp4" % (work, i))
        clip_ok = False
        if aud_ok and (img_ok or src_ok):
            clip_ok = valid_clip("%s/%d.mp4" % (work, i), _dur("%s/%d.mp3" % (work, i)) + 0.4)

        # لو الصوت أو الصورة ناقصين، الكليب القديم يتمسح عشان ما يتدمجش
        if sc.get("clip") and not clip_ok or (not clip_ok and os.path.exists("%s/%d.mp4" % (work, i))):
            try:
                os.remove("%s/%d.mp4" % (work, i))
            except OSError:
                pass
        for key, ok in (("image", img_ok), ("audio", aud_ok), ("clip", clip_ok)):
            if bool(sc.get(key)) != ok:
                log("state fix: scene %d %s %s -> %s" % (i + 1, key, sc.get(key), ok))
                sc[key] = ok
                fixed += 1
        # لو الصوت اتعاد، الكليب لازم يتعاد
        if not aud_ok:
            sc["clip"] = False

    if job.get("final"):
        if not final_path or not valid_clip(final_path):
            log("state fix: final=True but final video missing/invalid -> False")
            job["final"] = False
            fixed += 1
    if job.get("uploaded") and not (job.get("video_id") or job.get("fb_video_id")
                                    or job.get("tiktok_done")):
        log("state fix: uploaded=True but no platform id -> False")
        job["uploaded"] = False
        fixed += 1
    return fixed
