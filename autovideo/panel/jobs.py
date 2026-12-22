"""تشغيل وإيقاف وإعادة محاولة الفيديوهات من اللوحة."""
import json
import os
import signal
import subprocess
import sys
import threading
import time

from autovideo import config, state

LOCK_FILE = os.path.join(config.BASE, ".lock")
LOG_FILE = os.path.join(config.BASE, "panel.log")
CUSTOM_FILE = os.path.join(config.BASE, "custom_settings.json")
HIST_FILE = os.path.join(config.BASE, "history.json")

START_LOCK = threading.Lock()
process = None
UNCERTAIN_KEYS = ("yt_upload_uncertain", "fb_upload_uncertain",
                  "tiktok_upload_uncertain", "ig_publish_uncertain",
                  "ig_upload_uncertain")
PLATFORM_ID = {"youtube": "video_id", "facebook": "fb_video_id",
               "tiktok": "tiktok_done", "instagram": "ig_media_id"}


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def to_int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def to_float(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def reset_state():
    """يمسح الفيديو الحالي بس يحافظ على المواضيع المستخدمة عشان ما تتكررش."""
    old = read_json(state.STATE_FILE, {}) or {}
    keep = {"used_topics": old.get("used_topics", []), "job": None}
    if old.get("last_fmt"):
        keep["last_fmt"] = old["last_fmt"]
    try:
        write_json(state.STATE_FILE, keep)
    except Exception:
        pass


def lock_pid():
    """لو فيه فيديو شغال (من اللوحة أو من الكرون) يرجّع رقم عمليته."""
    try:
        try:
            import fcntl
        except ImportError:  # ويندوز
            from autovideo.compat import fcntl_shim as fcntl
        f = open(LOCK_FILE, "a+")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
            return None
        except OSError:
            f.seek(0)
            try:
                return int((f.read() or "0").strip() or 0) or -1
            except Exception:
                return -1
    except Exception:
        return None


def scheduled_main_running():
    """يكشف تشغيل خارج عملية اللوحة، زي الجدولة."""
    try:
        r = subprocess.run(["pgrep", "-f", "[a]utovideo[.]pipeline[.]build|"
                                          "[a]uto_video(_candidate)?[.]py"],
                           capture_output=True, timeout=3)
        return r.returncode == 0
    except Exception:
        # عند تعذر الفحص نمنع البدء احتياطيًا.
        return True


def is_running():
    if process is not None and process.poll() is None:
        return True
    return lock_pid() is not None


def busy():
    return ((process is not None and process.poll() is None)
            or lock_pid() is not None or scheduled_main_running())


def kill(proc):
    """يقتل عملية مع مجموعتها، ولو فشل يقتلها لوحدها."""
    if proc is None or proc.poll() is not None:
        return False
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            return False
    return True


def kill_process():
    global process
    if process and process.poll() is None:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass


def start_job(cfg, runner=subprocess.Popen, python=sys.executable):
    """يكتب الإعدادات، يمسح حالة الفيديو القديم، ويشغّل التوليد في الخلفية."""
    global process
    write_json(CUSTOM_FILE, cfg)
    reset_state()
    log = open(LOG_FILE, "a", encoding="utf-8")
    log.write("\n--- NEW JOB %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
    log.flush()
    process = runner([python, "-u", "-m", "autovideo.pipeline.build"],
                     stdout=log, stderr=subprocess.STDOUT,
                     cwd=config.BASE, start_new_session=True)
    return process


def incomplete_job(st=None):
    """المهمة السابقة اتسابت ناقصة؟ (ما اترفعتش أو فيها رفع مش متأكد)."""
    st = state.load() if st is None else st
    job = (st or {}).get("job") or {}
    if not job:
        return False
    return (not job.get("uploaded")
            or bool(job.get("history_pending"))
            or any(job.get(k) for k in UNCERTAIN_KEYS)
            or bool(job.get("drive_cleanup_pending")))


def build_cfg(data, path="/api/start"):
    """الإعدادات اللي بتتكتب في custom_settings.json من جسم الطلب."""
    cfg = {
        "mode": data.get("mode", "auto"),
        "topic": (data.get("topic") or "").strip(),
        "scenes": to_int(data.get("scenes"), 10),
        "minutes": to_float(data.get("minutes"), 5),
        "save_local": bool(data.get("save_local", True)),
        "upload_yt": bool(data.get("upload_yt", True)),
        "upload_facebook": bool(data.get("upload_facebook", True)),
        "upload_tiktok": bool(data.get("upload_tiktok", False)),
        "upload_instagram": bool(data.get("upload_instagram", False)),
    }
    if path == "/api/redo":
        rid = data.get("id")
        rec = next((x for x in (read_json(HIST_FILE, []) or [])
                    if str(x.get("id")) == str(rid)), None)
        if not rec:
            return None
        cfg["redo_id"] = rec["id"]
        cfg["mode"] = "redo"
        cfg["topic"] = ""
        cfg["scenes"] = rec.get("scenes") or cfg["scenes"]
    return cfg


def resolve_final_path(job, st=None):
    """مسار الفيديو النهائي من مصادر متعددة، أو None."""
    for key in ("final_path", "final"):
        v = job.get(key)
        if isinstance(v, str) and os.path.isfile(v):
            return v
    work = os.path.join(config.BASE, "work", "final.mp4")
    if job.get("final") is True and os.path.isfile(work):
        return work
    return None


def retry_upload(platform, job, final, upload_one, save_cb, log_upload_error=None):
    """يعيد رفع منصة واحدة بعد ما يمسح علم الشك، مع حفظ المعرّف القديم في السجل."""
    existing = job.get(PLATFORM_ID.get(platform))
    if existing and log_upload_error:
        try:
            log_upload_error(platform, job, None, "retry_overwrite",
                             "manual retry overwrote existing id=%r" % existing,
                             extra={"recoverable_id": str(existing)})
        except Exception:
            pass
    for k in UNCERTAIN_KEYS:
        job.pop(k, None)
    if platform in PLATFORM_ID:
        job.pop(PLATFORM_ID[platform], None)
    return bool(upload_one(platform, job, final, state.load(), save_cb))
