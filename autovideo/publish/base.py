"""قواعد مشتركة لكل المنصات: حفظ الحالة، وأعلام "مش عارفين اترفع ولا لأ".

العلامة دي أخطر حاجة في المشروع: معناها إن الرفع ممكن يكون نجح فعلاً،
فإعادة المحاولة معناها نشر مكرر على قناة عامة.
"""
from autovideo.state import save as save_state

# علامة "النتيجة غير مؤكدة" لكل منصة، ومعرّف النشر اللي بيتسجل لو اتأكدنا.
UNCERTAIN_FLAGS = {
    "youtube": ("yt_upload_uncertain",),
    "facebook": ("fb_upload_uncertain",),
    "tiktok": ("tiktok_upload_uncertain",),
    "instagram": ("ig_upload_uncertain", "ig_publish_uncertain"),
}


def persist(st, save_callback):
    if st is not None:
        (save_callback or save_state)(st)


def mark_uncertain(job, key, st, save_callback):
    job[key] = True
    persist(st, save_callback)


def clear_uncertain(job, key, st, save_callback):
    job.pop(key, None)
    persist(st, save_callback)


def uncertain_flags(platform, job):
    return [f for f in UNCERTAIN_FLAGS.get(platform, ()) if job.get(f)]


def is_final_client_error(status):
    """4xx نهائي (مش مهلة ولا تحديد معدل)؟"""
    return status is not None and 400 <= status < 500 and status not in (408, 425, 429)
