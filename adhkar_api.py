# -*- coding: utf-8 -*-
"""adhkar_api.py — واجهة بيانات الأذكار للوحة التحكم
الدوال المطلوبة من panel.py و adhkar_auto.py:
  handle(path, data=None)  → dict
  items(cat)               → {"items": [...]}
  audio_bytes(cat)         → bytes | None
  load()                   → dict  (الجدول + الإعدادات)
"""
import json, os, urllib.request

BASE        = os.path.dirname(os.path.abspath(__file__))
RAW1        = os.path.join(BASE, "adhkar_raw_1.json")
SCHED_FILE  = os.path.join(BASE, "adhkar_schedule.json")
AUDIO_BASE  = "https://raw.githubusercontent.com/rn0x/Adhkar-json/main"

# ─── بيانات خام ───────────────────────────────────────────────────────────────

def _raw():
    return json.load(open(RAW1, encoding="utf-8"))

def _sched():
    if os.path.exists(SCHED_FILE):
        return json.load(open(SCHED_FILE, encoding="utf-8"))
    return {"days": {}, "fb": False, "save": True}

def _save_sched(s):
    json.dump(s, open(SCHED_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# ─── load() — تُستدعى من adhkar_auto.py ──────────────────────────────────────

def load():
    """يرجع dict فيه: sched (الجدول) + cats (التصنيفات)"""
    d = _raw()
    cats = [{"i": i, "n": x["category"], "audio": x.get("audio",""),
             "count": len(x.get("array",[]))} for i, x in enumerate(d)]
    return {"sched": _sched(), "cats": cats}

# ─── items(cat) — تُستدعى من panel.py عند /api/adhkar_generate ───────────────

def items(cat):
    """cat = int أو str رقمي → {"items": [{id, text, count?}, ...]}"""
    d = _raw()
    try:
        idx = int(cat)
    except (TypeError, ValueError):
        return {"items": [], "error": "bad cat"}
    if idx < 0 or idx >= len(d):
        return {"items": [], "error": "out of range"}
    arr = d[idx].get("array", [])
    result = []
    for item in arr:
        entry = {"id": item["id"], "text": item["text"]}
        if "count" in item:
            entry["count"] = item["count"]
        result.append(entry)
    return {"items": result}

# ─── audio_bytes(cat) — تُستدعى من panel.py عند /api/adhkar_audio ────────────

def audio_bytes(cat):
    """يحمّل ملف الصوت من GitHub ويرجع bytes، أو None لو فشل"""
    d = _raw()
    try:
        idx = int(cat)
    except (TypeError, ValueError):
        return None
    if idx < 0 or idx >= len(d):
        return None
    audio_path = d[idx].get("audio", "")
    if not audio_path:
        return None
    url = AUDIO_BASE + audio_path
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=60).read()
    except Exception:
        return None

# ─── handle(path, data=None) — تُستدعى من panel.py لكل /api/adhkar_* ─────────

def _cats_list():
    d = _raw()
    return [{"i": i, "n": x["category"],
             "count": len(x.get("array", []))} for i, x in enumerate(d)]

def handle(path, data=None):
    """
    GET  /api/adhkar_get    → {"sched": {...}, "cats": [...]}
    GET  /api/adhkar_items  → {"items": [...]}   (param: ?cat=N)
    POST /api/adhkar_set    (data = dict)         → {"ok": True}
    أي مسار غير معروف     → {"error": "unknown"}
    """
    # استخرج المسار بدون query string
    clean = path.split("?")[0].rstrip("/")
    qs    = path[len(clean)+1:] if "?" in path else ""

    # ─── GET /api/adhkar_get ───────────────────────────────────────────────
    if clean == "/api/adhkar_get":
        d = _raw()
        cats = [{"i": i, "n": x["category"],
                 "count": len(x.get("array", []))} for i, x in enumerate(d)]
        return {"sched": _sched(), "cats": cats}

    # ─── GET /api/adhkar_items ─────────────────────────────────────────────
    if clean == "/api/adhkar_items":
        # استخرج قيمة cat من query string
        cat_val = None
        for part in qs.split("&"):
            if part.startswith("cat="):
                cat_val = part[4:]
                break
        if cat_val is None:
            return {"error": "missing cat"}
        return items(cat_val)

    # ─── POST /api/adhkar_set ──────────────────────────────────────────────
    if clean == "/api/adhkar_set" and data is not None:
        try:
            _save_sched(data)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"error": "unknown"}
