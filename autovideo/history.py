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
    hour = int(getattr(t, "tm_hour", t[3]))
    minute = int(getattr(t, "tm_min", t[4]))
    return "%02d:%02d" % (hour, (minute // size) * size)


class HistoryUnreadableError(RuntimeError):
    """حالة النشر مجهولة لأن history.json موجود لكنه غير قابل للقراءة."""


def _scheduled_slot_datetime():
    """اقرأ هوية الموعد الأصلية من workflow_dispatch، لا ساعة بدء الـrunner."""
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if not event_path:
        return None
    try:
        with open(event_path, encoding="utf-8") as fh:
            event = json.load(fh)
        inputs = event.get("inputs") or {}
        raw = str(inputs.get("slot_at") or "").strip()
        if raw:
            value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if value.tzinfo is None:
                value = value.replace(tzinfo=ZoneInfo("UTC"))
            return value.astimezone(ZoneInfo("Africa/Cairo"))
        # main.yml يرسل publish_at بصيغة القاهرة المحلية YYYY-MM-DD HH:MM.
        raw = str(inputs.get("publish_at") or "").strip()
        if raw:
            value = datetime.strptime(raw, "%Y-%m-%d %H:%M")
            return value.replace(tzinfo=ZoneInfo("Africa/Cairo"))
    except Exception as exc:
        raise ValueError("تعذر قراءة هوية الموعد من GITHUB_EVENT_PATH: %s" %
                         repr(exc)[:160]) from exc
    return None


def slot_key(kind, when=None):
    """مفتاح السلوت. dispatch المجدول يحمل تاريخ/وقت الموعد الأصلي بصيغة Cairo."""
    if when is None:
        scheduled = _scheduled_slot_datetime()
        if scheduled is not None:
            return "%s@%s" % (kind, scheduled.strftime("%Y-%m-%dT%H:%M"))
    return "%s@%s" % (kind, slot_of(when))


def published_today(kind, day=None, path=None):
    """True فقط إذا السجل يثبت أن نفس الموعد/السلوت اتنشر.

    المفاتيح الجديدة تحمل تاريخ ووقت الموعد الأصلي. المفاتيح القديمة
    kind@HH:MM تظل مدعومة بمقارنة تاريخ سجل النشر.
    """
    if not kind or os.environ.get("AV_NO_SLOT_GUARD") == "1":
        return False
    match = re.match(r"^(.*)@(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})$", str(kind))
    legacy_records = []
    if match:
        base_kind, target_day, cairo_hhmm = match.group(1), match.group(2), match.group(3)
        legacy_records.append(("%s@%s" % (base_kind, cairo_hhmm), target_day))
        # النسخة القديمة كانت تستخدم time.localtime() على runner UTC؛ لذلك
        # سجل الموعد القديم قد يحمل ساعة/تاريخ UTC لا ساعة/تاريخ القاهرة.
        cairo_dt = datetime.strptime(target_day + " " + cairo_hhmm,
                                     "%Y-%m-%d %H:%M").replace(
                                         tzinfo=ZoneInfo("Africa/Cairo"))
        utc_dt = cairo_dt.astimezone(ZoneInfo("UTC"))
        legacy_records.append(("%s@%s" % (base_kind, utc_dt.strftime("%H:%M")),
                               utc_dt.strftime("%Y-%m-%d")))
    else:
        target_day = str(day or time.strftime("%Y-%m-%d"))[:10]
    path = path or HIST_FILE
    try:
        h = load(path)
    except Exception as exc:
        print("SLOT GUARD: history unreadable; refusing publish (%s)" % repr(exc)[:160],
              flush=True)
        raise HistoryUnreadableError(
            "history.json غير مقروء؛ أوقفنا النشر لأن حالة الموعد غير مؤكدة") from exc
    for x in h:
        if not isinstance(x, dict):
            continue
        nested = x.get("job") if isinstance(x.get("job"), dict) else {}
        saved_kind = x.get("kind") or nested.get("kind")
        saved_day = str(x.get("date") or "")[:10]
        if match:
            # المفتاح الكامل يحمل تاريخ الموعد؛ السجلات القديمة تحتاج مطابقة
            # التاريخ أيضًا حتى لا يقفل نشر اليوم بسبب نشر نفس الساعة أمس.
            if saved_kind == kind:
                return True
            if any(saved_kind == old_kind and saved_day == old_day
                   for old_kind, old_day in legacy_records):
                return True
        elif saved_kind == kind and saved_day == target_day:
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
