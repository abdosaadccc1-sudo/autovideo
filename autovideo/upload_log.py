"""upload_errors.jsonl — سطر منظم لكل فشل رفع، بتقرأه اللوحة والتقرير اليومي."""
import json
import os
import time

from autovideo import config

# الاختبارات بتشغّل مسارات الرفع بمخرجات وهمية، وكانت بتكتب في ملف الإنتاج
# نفسه: upload_errors.jsonl كان بيتلوّث بفشل تستات (draw failed / HTTP 403 /
# network died mid-upload)، فأي تقرير أو لوحة بتقراه كانت بتكدب. المتغيّر ده
# بيحوّل المسار لملف مؤقت في التستات (tests/helpers.py بيظبطه).
UPLOAD_LOG = (os.environ.get("AV_UPLOAD_LOG")
              or os.path.join(config.BASE, "upload_errors.jsonl"))


def log_upload_error(platform, job, code, reason, body, extra=None):
    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "platform": platform,
        "video_id": job.get("video_id") or job.get("fb_video_id") or job.get("ig_media_id"),
        "title": (job.get("title") or "")[:120],
        "http_code": code,
        "reason": (reason or "")[:300],
        "body": (body or "")[:600],
    }
    if extra:
        rec.update(extra)
    try:
        with open(UPLOAD_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as e:
        print("upload_log write failed:", e)


def tail_errors(n=20):
    try:
        with open(UPLOAD_LOG, encoding="utf-8") as f:
            lines = f.readlines()
        return [json.loads(x) for x in lines[-n:] if x.strip()]
    except Exception:
        return []
