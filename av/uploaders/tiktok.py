import os
from auto_video_candidate import BASE, build_desc
from av.upload_base import (
    persist as _save,
    mark_uncertain as _mark_uncertain,
    clear_uncertain as _clear_uncertain,
)

def upload_tiktok(job, video_path, st=None, save_callback=None, build_desc_fn=None):
    if build_desc_fn is None:
        build_desc_fn = build_desc
    import subprocess
    import sys
    print("📤 جاري رفع الفيديو على تيك توك...", flush=True)
    _mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
    try:
        args = [sys.executable, "-u", os.path.join(BASE, "tiktok_upload.py"), video_path]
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
        _mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("❌ نتيجة رفع تيك توك غير مؤكدة:", repr(e)[:150])
        return None
    if rc == 0:
        job["tiktok_done"] = True
        _clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        print("TikTok upload completed")
    elif rc == 75:
        _mark_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        try:
            from core.upload_log import log_upload_error
            log_upload_error("tiktok", job, None, "rc=75_uncertain",
                             "subprocess exit 75 — auto retry blocked")
        except Exception:
            pass
        print("TikTok upload uncertain - automatic retry blocked")
    else:
        _clear_uncertain(job, "tiktok_upload_uncertain", st, save_callback)
        try:
            from core.upload_log import log_upload_error
            log_upload_error("tiktok", job, None, "rejected",
                             "subprocess exit %d" % rc)
        except Exception:
            pass
        try:
            from core.notify import notify_upload_failure
            notify_upload_failure("TikTok", job.get("title", ""),
                                   "exit code %d" % rc)
        except Exception:
            pass
        print("❌ TikTok upload rejected, exit code:", rc)
    _save(st, save_callback)
    if rc == 0:
        return True
    if rc == 75:
        from av.errors import PermanentError
        raise PermanentError("tiktok upload uncertain (exit 75) - no retry")
    return None
