"""مكتبة الأذكار: النصوص والتصنيفات وجدول النشر.

adhkar_raw_1.json و adhkar_schedule.json بيفضلوا في جذر المشروع (مش جوه
الحزمة)، لأنهم بيانات المستخدم مش كود.
"""
import json
import os
import urllib.request

from autovideo import config

RAW_FILE = os.path.join(config.BASE, "adhkar_raw_1.json")
SCHED_FILE = os.path.join(config.BASE, "adhkar_schedule.json")
AUDIO_BASE = "https://raw.githubusercontent.com/rn0x/Adhkar-json/main"

DEFAULT_SCHED = {"days": {}, "fb": False, "save": True}


def raw(path=None):
    with open(path or RAW_FILE, encoding="utf-8") as f:
        return json.load(f)


def sched(path=None):
    path = path or SCHED_FILE
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return dict(DEFAULT_SCHED)


def save_sched(s, path=None):
    with open(path or SCHED_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def cats(path=None):
    """التصنيفات: رقمها واسمها وعدد الأذكار فيها."""
    return [{"i": i, "n": x["category"], "count": len(x.get("array", []))}
            for i, x in enumerate(raw(path))]


def load(path=None):
    """الجدول + التصنيفات (نفس اللي adhkar_auto بياخده)."""
    d = raw(path)
    return {"sched": sched(),
            "cats": [{"i": i, "n": x["category"], "audio": x.get("audio", ""),
                      "count": len(x.get("array", []))} for i, x in enumerate(d)]}


def items(cat, path=None):
    """أذكار تصنيف واحد. بيرجع {"items": [...]} أو {"items": [], "error": ...}."""
    d = raw(path)
    try:
        idx = int(cat)
    except (TypeError, ValueError):
        return {"items": [], "error": "bad cat"}
    if idx < 0 or idx >= len(d):
        return {"items": [], "error": "out of range"}
    out = []
    for item in d[idx].get("array", []):
        entry = {"id": item["id"], "text": item["text"]}
        if "count" in item:
            entry["count"] = item["count"]
        out.append(entry)
    return {"items": out}


def category_name(cat, path=None):
    """اسم التصنيف كما هو في الملف (بيستخدم في عنوان الفيديو)."""
    try:
        return raw(path)[int(cat)]["category"]
    except Exception:
        return None


def audio_bytes(cat, path=None, timeout=60):
    """ملف صوت التصنيف من GitHub، أو None لو فشل."""
    try:
        idx = int(cat)
    except (TypeError, ValueError):
        return None
    d = raw(path)
    if idx < 0 or idx >= len(d):
        return None
    audio_path = d[idx].get("audio", "")
    if not audio_path:
        return None
    try:
        req = urllib.request.Request(AUDIO_BASE + audio_path,
                                     headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=timeout).read()
    except Exception:
        return None


def handle(path, data=None):
    """موزّع مسارات /api/adhkar_* (نفس أسماء اللوحة القديمة)."""
    clean = path.split("?")[0].rstrip("/")
    qs = path[len(clean) + 1:] if "?" in path else ""
    if clean == "/api/adhkar_get":
        return {"sched": sched(), "cats": cats()}
    if clean == "/api/adhkar_items":
        cat_val = None
        for part in qs.split("&"):
            if part.startswith("cat="):
                cat_val = part[4:]
                break
        if cat_val is None:
            return {"error": "missing cat"}
        return items(cat_val)
    if clean == "/api/adhkar_set" and data is not None:
        try:
            save_sched(data)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    return {"error": "unknown"}
