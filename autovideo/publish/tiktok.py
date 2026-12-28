"""رفع تيك توك: بيشغّل tiktok_cli.py كعملية منفصلة.

كود الخروج 75 معناه "مش عارفين النتيجة" (الشبكة قطعت أو الرد ضاع)، فمفيش
إعادة محاولة تلقائية. أي كود تاني معناه رفض نهائي.

النجاح مش كود الخروج لوحده: لازم معرّف نشر حقيقي من تيك توك (publish_id).
المسار الافتراضي بيرفع مسودة للإنبوكس بسبب عدم اعتماد صلاحية النشر المباشر.
المسودة تسليم مقبول مؤقتًا وتتسجل في ``tiktok_draft_id``، لكنها لا تُسجل
كنشر عام؛ لا نعيد رفعها في كل تشغيل.
"""
import os
import re
import subprocess
import sys

from autovideo.config import BASE
from autovideo.errors import PermanentError
from autovideo.notify import notify_upload_failure
from autovideo.publish.base import clear_uncertain, mark_uncertain, persist
from autovideo.publish.desc import build_desc
from autovideo.upload_log import log_upload_error


# publish_id اللي الـCLI بيطبعه في آخر سطر بعد ما كل الأجزاء تتبعت.
PUBLISH_ID_RX = re.compile(r"publish_id:\s*(\S+)")


def direct_post_requested():
    """النشر العام يحتاج تصريح التطبيق ومفتاح تشغيل منفصلين معًا."""
    enabled = os.environ.get("TIKTOK_DIRECT_POST", "").strip().lower() in (
        "1", "true", "yes")
    approved = os.environ.get("TIKTOK_APP_APPROVED", "").strip().lower() in (
        "1", "true", "yes")
    return enabled and approved


def publish_id_from(output):
    """publish_id من خرج الـCLI، أو سلسلة فاضية لو مفيش."""
    m = PUBLISH_ID_RX.search(str(output or ""))
    return m.group(1) if m else ""


def upload_tiktok(job, video_path, st=None, save_callback=None, build_desc_fn=None):
    """رفع على تيك توك. بيرجع معرّف النشر، أو None، وبيرمي PermanentError
    لما النتيجة مش مؤكدة أو لما الخرج يبقى من غير publish_id."""
    build_desc_fn = build_desc_fn or build_desc
    print("📤 جاري رفع الفيديو على تيك توك...", flush=True)
    mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
    rc, out = None, ""
    try:
        args = [sys.executable, "-u",
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "tiktok_cli.py"),
                video_path]
        try:
            dpath = os.path.join(BASE, "tiktok_desc.txt")
            txt = (str(job.get("title", "")) + "\n\n" + build_desc_fn(job, "tt")).strip()
            with open(dpath, "w", encoding="utf-8") as f:
                f.write(txt)
            args.append(dpath)
        except Exception as e:
            print("تعذر تجهيز وصف تيك توك:", repr(e)[:100])
        # الخرج بيتجمّع عشان publish_id يتقري منه، وبيتطبع كله بعد كده عشان
        # اللوج يفضل فيه نفس السطور اللي كانت بتطلع على الشاشة قبل كده.
        proc = subprocess.run(args, timeout=3600, capture_output=True, text=True)
        rc = getattr(proc, "returncode", None)
        out = "%s%s" % (getattr(proc, "stdout", "") or "",
                        getattr(proc, "stderr", "") or "")
        for line in out.strip().splitlines():
            print(line, flush=True)
    except Exception as e:
        mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("❌ نتيجة رفع تيك توك غير مؤكدة:", repr(e)[:150])
        return None
    publish_id = publish_id_from(out)
    if rc == 0 and not publish_id:
        # كود خروج 0 من غير publish_id مش دليل على أي رفع: مفيش معرّف نعلّق
        # عليه نشر، وإعادة المحاولة ممكن ترفع نفس الفيديو تاني.
        mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        log_upload_error("tiktok", job, None, "no_publish_id",
                         "exit 0 with no publish_id - nothing proves the upload")
        print("❌ تيك توك رجع 0 من غير publish_id - مفيش دليل على رفع، ومفيش إعادة")
        persist(st, save_callback)
        raise PermanentError("tiktok exit 0 without publish_id - no retry")
    if rc == 0 and direct_post_requested():
        job["tiktok_id"] = publish_id
        job["tiktok_done"] = True
        job.pop("tiktok_draft_id", None)
        clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("TikTok: نشر مباشر - publish_id %s" % publish_id)
    elif rc == 0:
        # مسودة في الإنبوكس: معرّف حقيقي، بس لمسودة مش لفيديو منشور.
        job["tiktok_draft_id"] = publish_id
        # tiktok_done يعني إن خطوة التسليم للإنبوكس تمت، وليس أن الفيديو
        # أصبح منشورًا عامًا. المعرّف العام يظل حصريًا في tiktok_id.
        job["tiktok_done"] = True
        job.pop("tiktok_id", None)
        clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("TikTok: تم تسليم المسودة للإنبوكس (publish_id %s) - "
              "بانتظار تصريح التطبيق للنشر المباشر" % publish_id)
    elif rc == 75:
        mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        log_upload_error("tiktok", job, None, "rc=75_uncertain",
                         "subprocess exit 75 — auto retry blocked")
        print("TikTok upload uncertain - automatic retry blocked")
    else:
        clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        log_upload_error("tiktok", job, None, "rejected", "subprocess exit %d" % rc)
        notify_upload_failure("TikTok", job.get("title", ""), "exit code %d" % rc)
        print("❌ TikTok upload rejected, exit code:", rc)
    persist(st, save_callback)
    if job.get("tiktok_id"):
        return job["tiktok_id"]
    if job.get("tiktok_draft_id"):
        return job["tiktok_draft_id"]
    if rc == 75:
        raise PermanentError("tiktok upload uncertain (exit 75) - no retry")
    return None
