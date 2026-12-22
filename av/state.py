import json, os, threading, time
from av.errors import PermanentError
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(BASE, "state.json")
HIST = os.path.join(BASE, "history.json")
_LOCK = threading.Lock()
_JOB_KEEP = ("topic","topic_en","title","thumb_text","sources","style","description","tags","hashtags","chapters","required_uploads","save_local_required","ig_caption")
def _atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)
def load():
    if not os.path.exists(STATE):
        return {"used_topics": [], "job": None}
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
    except (ValueError, OSError) as e:
        raise PermanentError("state.json تالف؛ تم الحفاظ على الملف دون تغييره: " + str(e))
    if not isinstance(st, dict) or not isinstance(st.get("used_topics", []), list):
        raise PermanentError("state.json بنيته غير صالحة")
    if st.get("job") is not None and not isinstance(st.get("job"), dict):
        raise PermanentError("بيانات المهمة داخل state.json غير صالحة")
    return st
def save(st):
    with _LOCK:
        _atomic_write(STATE, st)
def hist_load():
    if not os.path.exists(HIST):
        return []
    with open(HIST, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("history.json ليس قائمة صالحة")
    return data
def hist_add(job, saved=None, tt_file=None, build_desc_fn=None, want=None):
    rid = job.get("hist_id")
    if rid is None:
        rid = int(time.time() * 1000)
        job["hist_id"] = rid
    job["history_pending"] = True
    try:
        j = {k: job.get(k) for k in _JOB_KEEP if k in job}
        j["scenes"] = [{"narration": x.get("narration",""), "tts": x.get("tts",""), "image_prompt": x.get("image_prompt",""), "search_query": x.get("search_query",""), "image": False, "audio": False, "clip": False} for x in job.get("scenes", [])]
        if not isinstance(want, dict):
            src = job.get("required_uploads")
            want = src if isinstance(src, dict) else {}
        platform_copy = dict(job.get("platform_copy") or {})
        platform_copy["instagram"] = {"caption": job.get("ig_caption", "")}
        rec = {"id": rid, "date": time.strftime("%Y-%m-%d %H:%M"), "title": job.get("title",""), "topic": job.get("topic",""), "scenes": len(job.get("scenes", [])), "yt": job.get("video_id") or None, "fb": job.get("fb_video_id") or None, "tt": bool(job.get("tiktok_done")), "ig": job.get("ig_media_id") or None, "ig_media_id": job.get("ig_media_id") or None, "ig_caption": job.get("ig_caption",""), "want": {k: bool(want.get(k, False)) for k in ("yt","fb","tt","ig")}, "platform_copy": platform_copy, "save_local": bool(job.get("save_local_required", False)), "saved": saved or job.get("saved_file"), "tt_file": tt_file or job.get("tt_file"), "redo_of": job.get("redo_of"), "job": j}
        h = [x for x in hist_load() if x.get("id") != rid]
        h.append(rec)
        _atomic_write(HIST, h[-200:])
        job["history_pending"] = False
        return True
    except Exception:
        job["history_pending"] = True
        return False
