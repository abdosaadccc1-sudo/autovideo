"""رفع تيك توك: بيشغّل tiktok_upload.py كعملية منفصلة.

كود الخروج 75 معناه "مش عارفين النتيجة" (الشبكة قطعت أو الرد ضاع)، فمفيش
إعادة محاولة تلقائية. أي كود تاني معناه رفض نهائي.
"""
import os
import subprocess
import sys

from autovideo.config import BASE
from autovideo.errors import PermanentError
from autovideo.notify import notify_upload_failure
from autovideo.publish.base import clear_uncertain, mark_uncertain, persist
from autovideo.publish.desc import build_desc
from autovideo.upload_log import log_upload_error


def upload_tiktok(job, video_path, st=None, save_callback=None, build_desc_fn=None):
    """رفع على تيك توك. بيرجع True أو None، وبيرمي PermanentError لو النتيجة غير مؤكدة."""
    build_desc_fn = build_desc_fn or build_desc
    print("📤 جاري رفع الفيديو على تيك توك...", flush=True)
    mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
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
        rc = subprocess.run(args, timeout=3600).returncode
    except Exception as e:
        mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("❌ نتيجة رفع تيك توك غير مؤكدة:", repr(e)[:150])
        return None
    if rc == 0:
        job["tiktok_done"] = True
        clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("TikTok upload completed")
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
    if rc == 0:
        return True
    if rc == 75:
        # نتيجة غير مؤكدة: مابنعيدش لوحدنا، ومابنوقّفش باقي المنصات.
        print("TikTok upload uncertain - no automatic retry, other platforms continue")
        return None
    return None
