"""Retry ذكي لكل منصة على حدة: فشل منصة مايوقفش الباقي.

أهم قاعدة: لو الرفع بقى "غير مؤكد"، مفيش إعادة محاولة. النشر المكرر على
قناة عامة مايتصلحش.
"""
import time

from autovideo import history
from autovideo.errors import PermanentError, QuotaStop
from autovideo.notify import notify_upload_failure
from autovideo.publish import facebook as facebook_platform
from autovideo.publish.base import uncertain_flags
from autovideo.publish.facebook import upload_facebook
from autovideo.publish.instagram import upload_instagram
from autovideo.publish.tiktok import upload_tiktok
from autovideo.publish.youtube import upload_youtube
from autovideo.upload_log import log_upload_error


def backoff(attempt, base=20, cap=900):
    return min(cap, base * (2 ** attempt))


FUNCS = {
    "youtube": upload_youtube,
    "facebook": upload_facebook,
    "tiktok": upload_tiktok,
    "instagram": upload_instagram,
}


def upload_one(platform, job, path, st, save_cb, max_attempts=3):
    """رفع على منصة واحدة فقط. ما يرميش استثناء للـ caller."""
    fn = FUNCS.get(platform)
    if fn is None:
        log_upload_error(platform, job, None, "unknown_platform", platform)
        return False

    # منصة مقفولة بالإعداد مش محاولة فاشلة: مفيش إعادة محاولة، والنتيجة
    # "skipped" مش False، عشان ما تتحسبش فشل في نتيجة التشغيل.
    if platform == "facebook" and facebook_platform.disabled():
        print(facebook_platform.FACEBOOK_SKIP_LINE, flush=True)
        return "skipped"

    last_err = None
    for attempt in range(max_attempts):
        try:
            if platform == "instagram":
                result = fn(job, path, st or {"job": job}, save_callback=save_cb)
            else:
                result = fn(job, path, st=st, save_callback=save_cb)
            if result:
                return True
            last_err = "returned None"
        except QuotaStop as e:
            log_upload_error(platform, job, None, "quota_stop", str(e))
            return False
        except PermanentError as e:
            log_upload_error(platform, job, None, "permanent", str(e))
            return False
        except Exception as e:
            last_err = "%s: %s" % (type(e).__name__, str(e)[:200])
            log_upload_error(platform, job, None, "exception", last_err)

        # لو الرفع بقى "غير مؤكد"، إعادة المحاولة ممكن تنشر الفيديو مرتين.
        flags = uncertain_flags(platform, job)
        if flags:
            msg = ("upload may have gone through (%s) - not retrying, "
                   "check the platform before trying again" % ", ".join(flags))
            log_upload_error(platform, job, None, "uncertain_no_retry", msg)
            notify_upload_failure(platform, job.get("title", ""), msg)
            print("[%s] %s" % (platform, msg))
            return False

        if attempt < max_attempts - 1:
            wait = backoff(attempt, base=30, cap=300)
            print("[%s] attempt %d failed: %s - retry in %ds"
                  % (platform, attempt + 1, last_err, wait))
            time.sleep(wait)

    notify_upload_failure(platform, job.get("title", ""),
                          last_err or "failed after %d attempts" % max_attempts)
    return False


def upload_all(platforms, job, path, st, save_cb):
    """يرفع على كل المنصات. الفشل في واحدة مايوقفش الباقي."""
    # حزام أمان: نفس النوع اتنشر النهاردة خلاص؟ مفيش نشر تاني النهاردة.
    kind = job.get("kind")
    if kind and history.published_today(kind):
        print("already published today, skipped (%s)" % kind, flush=True)
        return {p: "skipped" for p in platforms}
    results = {}
    for p in platforms:
        print("→ رفع على %s..." % p)
        results[p] = upload_one(p, job, path, st, save_cb)
        print("← %s: %s" % (p, "OK" if results[p] else "FAIL"))
    return results
