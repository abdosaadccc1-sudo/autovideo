"""history.json: كل فيديو اتنشر بمعرّفاته، ومصدر تنويع المواضيع.

الملف ده هو اللي بيمنع نشر نفس الفيديو مرتين ونفس الموضوع ورا بعضه.
"""
import json
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from autovideo import config
from autovideo.publish.desc import build_desc

# نفس سبب AV_UPLOAD_LOG: التستات كانت بتكتب سطور نشر وهمية في سجل الإنتاج.
HIST_FILE = (os.environ.get("AV_HISTORY_FILE")
             or os.path.join(config.BASE, "history.json"))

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


def slot_anchor():
    """الوقت الأصلي الذي أرسله Worker، محوّلًا إلى توقيت القاهرة."""
    raw = str(os.environ.get("AV_SLOT_AT") or "").strip()
    if not raw:
        event_path = str(os.environ.get("GITHUB_EVENT_PATH") or "").strip()
        if event_path:
            try:
                with open(event_path, encoding="utf-8") as event_file:
                    event = json.load(event_file)
                inputs = event.get("inputs") if isinstance(event, dict) else {}
                raw = str((inputs or {}).get("slot_at") or "").strip()
            except (OSError, ValueError, TypeError) as exc:
                raise ValueError("cannot read workflow event slot identity") from exc
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("AV_SLOT_AT must include a timezone")
        return stamp.astimezone(ZoneInfo("Africa/Cairo"))
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid AV_SLOT_AT; refusing to guess slot identity") from exc


def slot_of(when=None, size=30):
    """وقت السلوت الأصلي بتوقيت القاهرة، لا وقت بدء الـrunner المتأخر."""
    t = when if when is not None else slot_anchor()
    if t is None:
        t = time.localtime()
    if hasattr(t, "tm_hour"):
        hour, minute = int(t.tm_hour), int(t.tm_min)
    else:
        hour, minute = int(t.hour), int(t.minute)
    return "%02d:%02d" % (hour, (minute // size) * size)


def slot_key(kind, when=None):
    """مفتاح السلوت اللي بيتحفظ في السجل: "kind@HH:MM" (مثال adhkar@17:30)."""
    return "%s@%s" % (kind, slot_of(when))


def published_today(kind, day=None, path=None):
    """True لو السلوت ده اتنشر النهاردة.

    المفتاح هو "kind@HH:MM" (شوف slot_key): نفس النوع في سلوت تاني في نفس
    اليوم مسموح، ونفس السلوت مايتكررش. القفل ده هو اللي بيمنع التشغيل المكرر.
    ملف تاريخ تالف أو غير قابل للقراءة يرفع خطأ ويوقف المسار بدل السماح بالنشر
    عند غياب دليل؛ الاختبارات تقدر تتجاوزه صراحةً بـAV_NO_SLOT_GUARD.
    """
    if not kind or os.environ.get("AV_NO_SLOT_GUARD") == "1":
        return False
    anchor = slot_anchor()
    day = str(day or (anchor.strftime("%Y-%m-%d") if anchor else
                      time.strftime("%Y-%m-%d")))[:10]
    try:
        h = load(path)
    except Exception as exc:
        # سجل التاريخ هو حارس منع النشر المكرر؛ الشك هنا يمنع النشر بدل السماح به.
        raise RuntimeError("history unavailable; refusing duplicate-sensitive publish") from exc
    for x in h:
        if not isinstance(x, dict):
            continue
        nested = x.get("job") if isinstance(x.get("job"), dict) else {}
        if (x.get("kind") or nested.get("kind")) != kind:
            continue
        if str(x.get("date") or "")[:10] == day:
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
            "date": (slot_anchor().strftime("%Y-%m-%d %H:%M")
                     if slot_anchor() else time.strftime("%Y-%m-%d %H:%M")),
            "title": job.get("title", ""), "topic": job.get("topic", ""),
            "scenes": len(job.get("scenes", [])),
            "yt": job.get("video_id") or None,
            "fb": job.get("fb_video_id") or None,
            "tt": job.get("tiktok_draft_id") or bool(job.get("tiktok_done")),
            "tiktok_draft_id": job.get("tiktok_draft_id") or None,
            "ig": job.get("ig_media_id") or None,
            "ig_media_id": job.get("ig_media_id") or None,
            "ig_caption": job.get("ig_caption", ""),
            "fb_story": job.get("fb_story") or None,
            "want": {k: bool(want.get(k, False)) for k in ("yt", "fb", "tt", "ig")},
            "platform_copy": platform_copy,
            "save_local": bool(job.get("save_local_required", False)),
            "saved": saved or job.get("saved_file"),
            "tt_file": tt_file or job.get("tt_file"),
            "redo_of": job.get("redo_of"), "job": j
        }
        # صف سجل من غير ولا معرّف = "اتنشر" من غير دليل نشر (حصل ٣٠ ديسمبر:
        # الأذكار نشرت على يوتيوب/فيسبوك/إنستجرام والسطر اتكتب كله null).
        # السطر بيتكتب زي ما هو (حارس منع التكرار بيعتمد عليه) بس بيتوسم
        # وبيتكتب معاه صف خطأ صريح، عشان مفيش صف يبان كأنه نشر وهو مش دليل.
        _ids = [rec.get(k) for k in ("yt", "fb", "ig")]
        if not any(_ids):
            _wanted = [k for k in ("yt", "fb", "ig") if rec["want"].get(k)]
            if _wanted:
                rec["ids_missing"] = _wanted
                try:
                    from autovideo import upload_log
                    upload_log.log_upload_error(
                        "history", job, None, "publish_id_missing",
                        "صف سجل من غير أي معرّف منصة: %s" % ", ".join(_wanted),
                        extra={"kind": rec.get("kind"), "ids_missing": _wanted})
                except Exception as _le:
                    print("upload_log write failed:", repr(_le)[:100])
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
