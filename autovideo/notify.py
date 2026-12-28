"""إشعار على الموبايل عبر termux-notification، ومن غير أي إرسال على النت.

الفشل بيتكتب في upload_errors.jsonl الأول، عشان يفضل مسجل حتى لو
الإشعار نفسه فشل أو اتمنع مؤقتاً.

على رنر جيت هاب مفيش termux، فالإشعار كان بيضيع: Popen بيرمي
FileNotFoundError والسطر بيتكتب في اللوج وخلاص. المسار التاني ده بيوصل
لنفس المكان اللي صاحب المشروع بيشوف منه التشغيل: annotation على التشغيل
+ سطر في ملخص الـrun (GITHUB_STEP_SUMMARY). من غير أي مفتاح جديد.
"""
import os
import subprocess
import time
import urllib.request

from autovideo import config
from autovideo.upload_log import log_upload_error

_dedupe_cache = {}


def notify(title, msg, level="info", dedupe_key=None, cooldown=600):
    """إشعار على الموبايل. بيرجع False لو اتبعت نفس الإشعار قريب."""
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
        return True
    except Exception as e:
        # على GitHub Actions أو أي بيئة بعيدة: ابعت ntfy لو اتحدد topic اختياري.
        if ntfy_notice(title, msg, level):
            return True
        # fallback الحالي يفضل موجود حتى لو ntfy مش متظبط.
        if runner_notice(title, msg, level):
            return True
        print("notification failed (%s): %s" % (type(e).__name__, str(e)[:120]))
    return True


def ntfy_notice(title, msg, level="info", opener=None):
    """إرسال إشعار اختياري إلى ntfy.sh. لا يطبع الموضوع أو أي بيانات سرية."""
    topic = str(config.get("ntfy_topic") or os.environ.get("NTFY_TOPIC") or "").strip()
    if not topic:
        return False
    # topic جزء من عنوان URL ويعمل ككلمة سر؛ نرفض أي محارف غير متوقعة.
    if not topic.replace("-", "").replace("_", "").isalnum():
        print("ntfy skipped: topic contains unsupported characters")
        return False
    server = str(config.get("ntfy_server") or "https://ntfy.sh").strip().rstrip("/")
    if not server.startswith("https://"):
        print("ntfy skipped: HTTPS server required")
        return False
    url = server + "/" + topic
    safe_title = str(title or "AutoVideo").encode("ascii", "replace").decode("ascii")[:64]
    headers = {
        "Title": safe_title,
        "Priority": "4" if level == "error" else "3",
        "Content-Type": "text/plain; charset=utf-8",
    }
    request = urllib.request.Request(
        url, data=str(msg or "").encode("utf-8")[:3500], headers=headers, method="POST"
    )
    try:
        (opener or urllib.request.urlopen)(request, timeout=8).close()
        return True
    except Exception as exc:
        print("ntfy delivery failed (%s)" % type(exc).__name__)
        return False



def runner_notice(title, msg, level="info"):
    """إشعار من رنر جيت هاب من غير أي مفاتيح: annotation + ملخص التشغيل.

    بيرجع True لو الإشعار اتكتب، False لو إحنا مش على رنر.
    """
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    kind = "error" if level == "error" else "warning"
    text = ("%s: %s" % (title, msg)).replace("\n", " ")[:800]
    print("::%s::%s" % (kind, text), flush=True)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("**%s**\n\n%s\n\n" % (title, msg))
        except Exception as e:
            print("step summary failed (%s)" % type(e).__name__)
    return True


def notify_upload_failure(platform, title, reason):
    """سطر في اللوج + سطر في upload_errors.jsonl + إشعار واحد.

    الـ cooldown نص ساعة لكل (منصة، عنوان) عشان فشل متكرر ما يغرقش الموبايل.
    """
    reason = str(reason or "")[:300]
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "UPLOAD FAILED", platform, "-",
          str(title or "")[:60], "-", reason[:200])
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
