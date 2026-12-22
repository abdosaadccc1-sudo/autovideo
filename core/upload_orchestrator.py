"""Retry ذكي per-platform. فشل منصة مايوقفش الباقي."""
import time
from auto_video_candidate import QuotaStop, PermanentError, backoff
from core.upload_log import log_upload_error
from core.notify import notify_upload_failure


_FUNCS = None

# علامة "مش عارفين الفيديو اترفع ولا لأ" لكل منصة.
# لو العلامة دي اتحطت، معناها إن الرفع ممكن يكون نجح فعلاً،
# فإعادة المحاولة بتبقى خطر نشر مكرر. مستخدمة كمان في uncertain.py و main().
_UNCERTAIN_FLAGS = {
    "youtube": ("yt_upload_uncertain",),
    "facebook": ("fb_upload_uncertain",),
    "tiktok": ("tiktok_upload_uncertain",),
    "instagram": ("ig_upload_uncertain", "ig_publish_uncertain"),
}


def _get_funcs():
    global _FUNCS
    if _FUNCS is None:
        import uploaders
        _FUNCS = {
            "youtube":   uploaders.upload_youtube,
            "facebook":  uploaders.upload_facebook,
            "tiktok":    uploaders.upload_tiktok,
            "instagram": uploaders.upload_instagram,
        }
    return _FUNCS


def _uncertain_flags(platform, job):
    return [f for f in _UNCERTAIN_FLAGS.get(platform, ()) if job.get(f)]


def upload_one(platform, job, path, st, save_cb, max_attempts=3):
    """رفع على منصة واحدة فقط. ما يرميش استثناء للـ caller."""
    fn = _get_funcs().get(platform)
    if fn is None:
        log_upload_error(platform, job, None, "unknown_platform", platform)
        return False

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
        flags = _uncertain_flags(platform, job)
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
    results = {}
    for p in platforms:
        print("→ رفع على %s..." % p)
        results[p] = upload_one(p, job, path, st, save_cb)
        print("← %s: %s" % (p, "OK" if results[p] else "FAIL"))
    return results
