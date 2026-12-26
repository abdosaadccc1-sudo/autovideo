"""قاعدة النشر: البناء قبل النشر بـ١٠ ساعات، والنسخة بتتبعت للمستخدم قبلها.

الترتيب اللي القاعدة بتفرضه:
  ١. المهمة بتتبني وتتخزن في وقت build_at (نشر الموعد ناقص ١٠ ساعات).
  ٢. النسخة (فيديو أو كاروسيل) بتتبعت للمستخدم: review_copy بيرجّع اللي يتبعت.
  ٣. النشر مايحصلش غير بعد الموعد **وبعد** موافقة مسجلة على المهمة نفسها.

الموافقة بتتسجل في المهمة (state.json) عشان تفضل مع المهمة لو التشغيل اتقطع،
ومفيش مفتاح سحري بيعدّي من غيرها. الرفض بيمنع النشر نهائيًا.
"""
import datetime

LEAD_HOURS = 10
STATUS_WAITING = "awaiting_review"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"


def _dt(value):
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.datetime.fromtimestamp(value)
    text = str(value or "").strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                "%Y-%m-%dT%H:%M"):
        try:
            return datetime.datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    raise ValueError("وقت غير مفهوم: %r" % (value,))


def build_at(publish_at, lead_hours=LEAD_HOURS):
    """وقت البناء = وقت النشر ناقص المهلة."""
    return _dt(publish_at) - datetime.timedelta(hours=lead_hours)


def stage(job, publish_at, now=None, lead_hours=LEAD_HOURS, kind=None):
    """يسجل المهمة كـ«مبنية ومستنية المراجعة» على موعد نشر معروف."""
    if not isinstance(job, dict):
        raise TypeError("job لازم يكون dict")
    publish = _dt(publish_at)
    now = _dt(now) if now is not None else datetime.datetime.now()
    job["kind"] = kind or job.get("kind") or ""
    job["publish_after"] = publish.strftime("%Y-%m-%dT%H:%M:%S")
    job["build_at"] = build_at(publish, lead_hours).strftime("%Y-%m-%dT%H:%M:%S")
    job["staged_at"] = now.strftime("%Y-%m-%dT%H:%M:%S")
    job["review"] = {"status": STATUS_WAITING, "since": job["staged_at"]}
    return job


def review_copy(job):
    """النسخة اللي تتبعت للمستخدم قبل النشر، أو None لو المهمة مش جاهزة."""
    job = job or {}
    if not job.get("publish_after"):
        return None
    copy = {"kind": job.get("kind") or "", "title": job.get("title") or "",
            "publish_after": job["publish_after"],
            "files": [], "links": []}
    for key in ("final", "saved_file"):
        if job.get(key):
            copy["files"].append(job[key])
    carousel = job.get("carousel") or {}
    copy["files"].extend(carousel.get("slides") or [])
    if carousel.get("manifest"):
        copy["files"].append(carousel["manifest"])
    for key in ("drive_file", "video_url", "drive_link"):
        if job.get(key):
            copy["links"].append(job[key])
    if not copy["files"] and not copy["links"]:
        return None
    return copy


def approve(job, by="user", now=None):
    """تسجيل موافقة المستخدم على النسخة."""
    if not isinstance(job, dict) or not job.get("publish_after"):
        raise ValueError("مفيش مهمة مبنية تستنى موافقة")
    job["review"] = {"status": STATUS_APPROVED, "by": str(by),
                     "at": (_dt(now) if now is not None else datetime.datetime.now())
                     .strftime("%Y-%m-%dT%H:%M:%S")}
    return job["review"]


def reject(job, by="user", now=None, why=""):
    if not isinstance(job, dict) or not job.get("publish_after"):
        raise ValueError("مفيش مهمة مبنية تترفض")
    job["review"] = {"status": STATUS_REJECTED, "by": str(by),
                     "at": (_dt(now) if now is not None else datetime.datetime.now())
                     .strftime("%Y-%m-%dT%H:%M:%S"), "why": str(why or "")[:200]}
    return job["review"]


def can_publish(job, now=None):
    """(ننشر؟، السبب). النشر محتاج الموعد + موافقة مسجلة، والاتنين مع بعض."""
    job = job or {}
    now = _dt(now) if now is not None else datetime.datetime.now()
    if not job.get("publish_after"):
        return False, "مفيش موعد نشر مسجل للمهمة"
    review = job.get("review") or {}
    status = review.get("status")
    if status == STATUS_REJECTED:
        return False, "المستخدم رفض النسخة"
    if status != STATUS_APPROVED:
        return False, "النسخة لسه مستنية موافقة المستخدم"
    if now < _dt(job["publish_after"]):
        return False, "لسه قبل الموعد (%s)" % job["publish_after"]
    return True, "ok"
