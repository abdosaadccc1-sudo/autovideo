"""state.json: المهمة الحالية وأعلام المشاهد ونتائج الرفع.

بيتحفظ ذرياً (ملف مؤقت ثم os.replace) عشان قطع الكهربا أو قتل Termux ما
يسيبش ملف نصه مكتوب. وreconcile بيطابق الأعلام مع الملفات الفعلية.
"""
import json
import os
import threading
import time

from autovideo import config
from autovideo.errors import PermanentError
from autovideo.media.video import duration_or_zero as _dur

# نفس سبب AV_UPLOAD_LOG: التستات كانت بتكتب حالة وهمية في ملف الإنتاج.
STATE_FILE = (os.environ.get("AV_STATE_FILE")
              or os.path.join(config.BASE, "state.json"))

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


def run_id():
    """معرّف التشغيل: من GitHub Actions لو موجود، وإلا الوقت الحالي."""
    return os.environ.get("GITHUB_RUN_ID") or ("local-" + time.strftime("%Y%m%d%H%M%S"))


def begin_run(st, rid=None):
    """يعلّم بداية تشغيل. العلامة دي هي اللي بتمنع النشر المكرر في الجدولة."""
    st["run"] = {"id": rid or run_id(), "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "finished": False}
    return st["run"]["id"]


def end_run(st):
    """يعلّم إن التشغيل خلص. لو ما اتناداتش (انهيار)، العلامة تفضل مفتوحة."""
    r = st.get("run")
    if isinstance(r, dict):
        r["finished"] = True
        r["ended"] = time.strftime("%Y-%m-%dT%H:%M:%S")


def mid_job_reason(st, rid=None):
    """سبب رفض النشر في تشغيل مجدول، أو "" لو مفيش سبب.

    الحالة اللي بنحمي منها: التشغيل اللي فات رفع الفيديو وما لحقش يسجّل، أو
    وقف في نص المهمة، فالنسخة اللي معانا بتقول «مهمة مفتوحة». تشغيل جديد في
    الحالة دي معناه احتمال نشر مكرر، فبنرفض ونطلب تدخل.
    """
    run = (st or {}).get("run") or {}
    if not isinstance(run, dict) or not run.get("id"):
        return ""
    if run.get("finished") or (rid and run.get("id") == rid):
        return ""
    job = (st or {}).get("job")
    if not job:
        return ""
    # مهمة خلصت بشكل طبيعي أو اتلقطت كمكتملة مابتقفلش الجدولة: مفيش خطر نشر
    # مكرر، والحالة دي _discard_stale_job بيتعامل معاها. اللي بيمنع التشغيل
    # المجدول هو مهمة لسه مفتوحة من تشغيل ماتقفلش، لأن ده معناه إن العملية
    # اتقطعت في نص شغل ومش عارفين وصلت لفين.
    if not is_incomplete(job):
        return ""
    if has_uncertain_upload(job):
        return ("التشغيل اللي فات (%s) ساب مهمة مفتوحة مع رفع مش متأكد منه (%s)، "
                "ومش هننشر من غير تدخل: شغّل مرة يدوي عشان تتأكد أو امسح علامة "
                "الرفع من state.json"
                % (run.get("id"), run.get("stage") or "بدون مرحلة"))
    return ("التشغيل اللي فات (%s) ساب مهمة مفتوحة (%s) من غير ما يقفل العلامة، "
            "وممكن يكون اتقطع في نص الرفع: شغّل مرة يدوي عشان تتأكد، أو اقفل "
            "العلامة في state.json لو متأكد إنه مرفعش"
            % (run.get("id"), run.get("stage") or "بدون مرحلة"))


# نتايج التشغيل اللي معناها «خلص بشكل طبيعي»: المهمة بعدها مابتقفلش الجدولة،
# ولو الفيديو مرفعش (publish=false) ده اختيار مش عطل.
NORMAL_ENDS = ("SUCCESS", "INCOMPLETE", "SCRIPT_ONLY")


def is_incomplete(job):
    """المهمة دي لسه محتاجة تشغيل تاني؟ (نفس شروط زر البدء في اللوحة)."""
    if not job:
        return False
    if job.get("last_result") in NORMAL_ENDS and not has_uncertain_upload(job) \
            and not job.get("history_pending"):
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
    """كل منصة مطلوبة وصلت لحالة التسليم المتفق عليها.

    تيك توك: النشر المباشر يحتاج tiktok_id، لكن مسودة الإنبوكس حالة تسليم
    مقبولة مؤقتًا لحين تصريح التطبيق؛ لا نسميها منشورًا عامًا.
    """
    return (
        (not required.get("yt") or bool(job.get("video_id"))) and
        (not required.get("fb") or bool(job.get("fb_video_id"))) and
        (not required.get("tt") or bool(job.get("tiktok_id") or job.get("tiktok_draft_id"))) and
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
