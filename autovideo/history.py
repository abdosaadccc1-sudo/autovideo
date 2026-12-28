"""history.json: كل فيديو اتنشر بمعرّفاته، ومصدر تنويع المواضيع.

الملف ده هو اللي بيمنع نشر نفس الفيديو مرتين ونفس الموضوع ورا بعضه.
"""
import json
import os
import re
import time

from autovideo import config
from autovideo.publish.desc import build_desc

HIST_FILE = os.path.join(config.BASE, "history.json")

_JOB_KEEP = ("kind", "topic", "topic_en", "title", "thumb_text", "sources",
             "style", "description", "tags", "hashtags", "chapters",
             "required_uploads", "save_local_required", "ig_caption")


def load(path=None):
    """history.json كقائمة. بيرمي ValueError لو الملف مش قائمة (مش بيتعامل كفاضي)."""
    path = path or HIST_FILE
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("history.json ليس قائمة صالحة")
    return data


def slot_of(when=None, size=30):
    """الساعة اللي السلوت بيبدأ فيها: "HH:MM" مقرّبة لتحت لأقرب نص ساعة.

    المواعيد كلها على :00 أو :30 أو :17، فالتقريب ده بيرجّع وقت الموعد نفسه
    مهما اتأخر التشغيل دقايق. اللي بيتحسب هو سلوت التشغيل مش نوع المحتوى:
    أذكار ٠٥:٣٠ وأذكار ١٧:٣٠ سلوتين مختلفين.
    """
    t = when if when is not None else time.localtime()
    # datetime-like objects expose attributes but are not necessarily subscriptable.
    hour = int(t.tm_hour if hasattr(t, "tm_hour") else
                t.hour if hasattr(t, "hour") else t[3])
    minute = int(t.tm_min if hasattr(t, "tm_min") else
                  t.minute if hasattr(t, "minute") else t[4])
    return "%02d:%02d" % (hour, (minute // size) * size)


def explicit_slot_key(kind):
    """مفتاح موثوق مرسل صراحة من المجدول؛ لا نخمنه من ساعة runner."""
    explicit = (os.environ.get("AV_SLOT_KEY") or "").strip()
    prefix, sep, hhmm = explicit.partition("@")
    if (sep and prefix == str(kind)
            and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hhmm)):
        return explicit
    return None


def slot_key(kind, when=None):
    """مفتاح السلوت؛ fallback محلي للتشخيص فقط، وليس هوية جدولة موثوقة."""
    return explicit_slot_key(kind) or ("%s@%s" % (kind, slot_of(when)))


def published_today(kind, day=None, path=None):
    """True when this kind/slot may already have been delivered today.

    Explicit scheduler keys distinguish two slots of the same kind. Legacy rows
    without a key conservatively block same-kind delivery for that day. A corrupt
    or unreadable history also fails closed; AV_NO_SLOT_GUARD is test-only.
    """
    if not kind or os.environ.get("AV_NO_SLOT_GUARD") == "1":
        return False
    day = str(day or time.strftime("%Y-%m-%d"))[:10]
    try:
        h = load(path)
    except Exception:
        # An unreadable history cannot prove that this slot was not already delivered.
        # Fail closed to prevent duplicate public uploads.
        return True
    for x in h:
        if not isinstance(x, dict):
            continue
        nested = x.get("job") if isinstance(x.get("job"), dict) else {}
        recorded_kind = x.get("kind") or nested.get("kind")
        current_key = explicit_slot_key(kind)
        # Backward compatibility: older adhkar records encoded the slot inside kind,
        # e.g. "adhkar@05:30", instead of storing a separate slot_key.
        legacy_composite_key = None
        if isinstance(recorded_kind, str) and recorded_kind.startswith(str(kind) + "@"):
            legacy_composite_key = recorded_kind
            recorded_kind = kind
        if recorded_kind != kind:
            continue
        if str(x.get("date") or "")[:10] != day:
            continue
        recorded_key = (x.get("slot_key") or nested.get("slot_key")
                        or legacy_composite_key)
        if current_key and recorded_key:
            if recorded_key == current_key:
                return True
            # A different, explicitly recorded slot of this kind is independent.
            continue
        # Missing identity on either side (legacy record or unkeyed current run):
        # conservatively block; never infer a slot from the runner timezone.
        return True
    return False


def add(job, saved=None, tt_file=None, build_desc_fn=None, want=None, custom=None,
        path=None):
    """يسجل المهمة بمعرّف ثابت (hist_id) بدل ما يكررها لو اتنادت مرتين.

    بيرجع True لو اتحفظ. أي فشل بيخلي job["history_pending"] = True عشان
    التشغيل الجاي يعيد المحاولة، والملف القديم ما بيتلمسش.
    """
    build_desc_fn = build_desc_fn or build_desc
    custom = config.CUSTOM_CFG if custom is None else custom
    hist = path or HIST_FILE
    rid = job.get("hist_id")
    if rid is None:
        rid = int(time.time() * 1000)
        job["hist_id"] = rid
    job["history_pending"] = True
    try:
        j = {k: job.get(k) for k in _JOB_KEEP if k in job}
        j["scenes"] = [
            {"narration": x.get("narration", ""), "tts": x.get("tts", ""),
             "image_prompt": x.get("image_prompt", ""),
             "search_query": x.get("search_query", ""),
             "image": False, "audio": False, "clip": False}
            for x in job.get("scenes", [])
        ]
        if not isinstance(want, dict):
            src = job.get("required_uploads")
            want = src if isinstance(src, dict) else {
                "yt": bool(custom.get("upload_yt", True)),
                "fb": bool(custom.get("upload_facebook", False)),
                "tt": bool(custom.get("upload_tiktok", False)),
            }
        platform_copy = job.get("platform_copy")
        if not isinstance(platform_copy, dict):
            platform_copy = {}
        platform_copy = dict(platform_copy)
        platform_copy["instagram"] = {"caption": job.get("ig_caption", "")}
        try:
            _t = str(job.get("title") or job.get("topic") or "")
            _kw = job.get("tags") or job.get("keywords") or []
            if not isinstance(_kw, list):
                _kw = []
            if not platform_copy.get("youtube"):
                platform_copy["youtube"] = {"title": _t, "description": build_desc_fn(job, "yt"),
                                            "tags": [str(x) for x in _kw]}
            if not platform_copy.get("facebook"):
                platform_copy["facebook"] = {"title": _t, "description": build_desc_fn(job, "fb")}
            if not platform_copy.get("tiktok"):
                platform_copy["tiktok"] = {"text": (_t + "\n\n" + build_desc_fn(job, "tt")).strip()}
        except Exception as _e:
            print("platform_copy build failed:", repr(_e)[:100], flush=True)
        rec = {
            "id": rid, "kind": job.get("kind"),
            "slot_key": explicit_slot_key(job.get("kind")) if job.get("kind") else None,
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "title": job.get("title", ""), "topic": job.get("topic", ""),
            "scenes": len(job.get("scenes", [])),
            "yt": job.get("video_id") or None,
            "fb": job.get("fb_video_id") or None,
            "tt": bool(job.get("tiktok_done")),
            "ig": job.get("ig_media_id") or None,
            "ig_media_id": job.get("ig_media_id") or None,
            "ig_caption": job.get("ig_caption", ""),
            "want": {k: bool(want.get(k, False)) for k in ("yt", "fb", "tt", "ig")},
            "platform_copy": platform_copy,
            "save_local": bool(job.get("save_local_required", False)),
            "saved": saved or job.get("saved_file"),
            "tt_file": tt_file or job.get("tt_file"),
            "redo_of": job.get("redo_of"), "job": j
        }
        h = [x for x in load(hist) if x.get("id") != rid]
        h.append(rec)
        tmp = hist + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(h[-200:], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, hist)
        job["history_pending"] = False
        print("History saved:", rec["title"])
        return True
    except Exception as e:
        job["history_pending"] = True
        print("History save failed:", repr(e)[:100])
        return False


def recent_topics(limit=60):
    """آخر المواضيع المنشورة، من غير القرآن، لتنويع المواضيع الجديدة."""
    try:
        h = load()
    except Exception:
        return []
    out = []
    for x in (h if isinstance(h, list) else []):
        t = str(x.get("topic") or "").strip()
        if not t:
            continue
        n = re.sub(r"[\u064B-\u065F\u0670]", "", t)
        if n.startswith("سورة") or "القرآن" in n or "Quran" in t:
            continue
        out.append(t)
    return out[-limit:]
