"""سرعة القراءة الفعلية: بتتقاس من صوت كل تشغيل وبتتخزن، بدل رقم ثابت.

الرقم اليدوي كان بيتحرك 15% بين تشغيل وتشغيل (98.6، 109، 96، 92.6)، وكل تقدير
غلط بينتج إما فيديو قصير أو بناء واقف عند بوابة الطول. هنا بنخزن سرعة كل تشغيل
وناخد وسيط آخر 5 تشغيلات، عشان تشغيل غريب واحد مايحركش التقدير. لو حد ثبّت
voice_wpm في الإعدادات، القيمة دي هي اللي تكسب.
"""
import json
import os
import statistics
import time

from autovideo import config

HISTORY_FILE = "pace_history.json"
WINDOW = 5          # آخر 5 تشغيلات
KEEP = 20           # بنحفظ 20 ونستخدم 5
DEFAULT_WPM = 100.0


def history_path(base=None):
    return os.path.join(base or config.BASE, HISTORY_FILE)


def load(base=None):
    """[(wpm, date)] مرتبة من الأحدث للأقدم."""
    try:
        with open(history_path(base), encoding="utf-8") as f:
            rows = json.load(f)
    except Exception:
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            wpm = float((r or {}).get("wpm"))
        except (TypeError, ValueError, AttributeError):
            continue
        if wpm > 0:
            out.append((round(wpm, 1), str((r or {}).get("date") or "")))
    return out


def record(wpm, base=None, when=None):
    """يسجّل سرعة التشغيل ده مع تاريخه، وبيرجع القيمة المخزنة أو None."""
    try:
        wpm = round(float(wpm), 1)
    except (TypeError, ValueError):
        return None
    if wpm <= 0:
        return None
    rows = [{"wpm": w, "date": d} for w, d in load(base)]
    rows.insert(0, {"wpm": wpm,
                    "date": when or time.strftime("%Y-%m-%dT%H:%M:%S")})
    path = history_path(base)
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows[:KEEP], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        print("LENGTH pace: could not save (%r)" % (e,), flush=True)
    return wpm


def median_wpm(rows=None, window=WINDOW, base=None):
    """وسيط آخر window تشغيلات، أو 0 لو مفيش قياسات."""
    values = [w for w, _d in (rows if rows is not None else load(base))[:window]]
    return round(statistics.median(values), 1) if values else 0.0


def resolve(cfg=None, base=None):
    """(wpm, source, rows). المصدر: config أو median أو default."""
    cfg = config.CFG if cfg is None else cfg
    try:
        pinned = float(cfg.get("voice_wpm") or 0)
    except (TypeError, ValueError):
        pinned = 0.0
    rows = load(base)
    # القيمة اللي apply كتبها مش «تثبيت من الإعدادات»: لو لقيناها بنعيد الحساب
    if pinned > 0 and not cfg.get("_pace_wpm_applied"):
        return pinned, "config", rows
    med = median_wpm(rows)
    if med > 0:
        return med, "median", rows
    return DEFAULT_WPM, "default", rows


def log_line(wpm, source, rows):
    if source == "config":
        return "LENGTH pace: %g wpm (config voice_wpm pins it)" % wpm
    if source == "median":
        vals = ", ".join("%g" % w for w, _d in rows[:WINDOW])
        return ("LENGTH pace: %g wpm (median of last %d run%s: %s)"
                % (wpm, min(len(rows), WINDOW),
                   "" if min(len(rows), WINDOW) == 1 else "s", vals))
    return ("LENGTH pace: %g wpm (no measured pace yet, config default %.0f)"
            % (wpm, DEFAULT_WPM))


def apply(cfg=None, base=None, log=print):
    """يحل السرعة ويكتبها في cfg، عشان كل المراحل تستخدم نفس الرقم."""
    cfg = config.CFG if cfg is None else cfg
    wpm, source, rows = resolve(cfg, base)
    if source != "config":
        cfg["voice_wpm"] = wpm
        cfg["_pace_wpm_applied"] = True
    log(log_line(wpm, source, rows))
    return wpm
