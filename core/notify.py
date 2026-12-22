import subprocess
import time

from core.upload_log import log_upload_error

_dedupe_cache = {}


def notify(title, msg, level="info", dedupe_key=None, cooldown=600):
    """إشعار على الموبايل. بيرجع False لو اتبعت نفس الإشعار قريب.

    مفيش أي إرسال على النت هنا: الإشعار بيمشي على termux-notification بس.
    لو الإشعار نفسه فشل، بيتكتب في اللوج عشان ما يضيعش.
    """
    if dedupe_key:
        last = _dedupe_cache.get(dedupe_key, 0)
        if time.time() - last < cooldown:
            return False
        _dedupe_cache[dedupe_key] = time.time()

    args = ["termux-notification", "--title", str(title)[:64], "--content", str(msg)[:300],
            "--priority", "high" if level == "error" else "default"]
    if level == "error":
        args += ["--sound", "--vibrate", "400,200,400"]
    try:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("notification failed (%s): %s" % (type(e).__name__, str(e)[:120]))
    return True


def notify_upload_failure(platform, title, reason):
    """فشل رفع: سطر واحد في upload_errors.jsonl، وبعده إشعار على الموبايل.

    السطر بيتكتب الأول عشان الفشل يفضل مسجل في اللوحة حتى لو الإشعار
    نفسه فشل أو اتمنع مؤقتًا.
    """
    reason = str(reason or "")[:300]
    # سطر في اللوج العادي (الكرون بيحوّل الـ stdout لـ log.txt، واللوحة وdoctor بيقروا منه)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "UPLOAD FAILED", platform, "-",
          str(title or "")[:60], "-", reason[:200])
    # وسطر واحد في upload_errors.jsonl عشان الفشل يفضل مسجل حتى لو الإشعار فشل
    try:
        log_upload_error(platform, {"title": title}, None, "upload_failed", reason)
    except Exception as e:
        print("upload_log write failed: %s" % (type(e).__name__,))
    return notify(
        "فشل رفع %s" % platform,
        "الفيديو: %s\nالسبب: %s" % (title, reason),
        level="error",
        dedupe_key="fail:%s:%s" % (platform, (title or "")[:40]),
        cooldown=1800,
    )
