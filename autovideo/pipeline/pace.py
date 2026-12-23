"""سرعة القراءة الفعلية: بتتقاس من صوت كل تشغيل وبتتخزن، بدل رقم ثابت.

الرقم اليدوي كان بيتحرك 15% بين تشغيل وتشغيل (98.6، 109، 96، 92.6)، وكل تقدير
غلط بينتج إما فيديو قصير أو بناء واقف عند بوابة الطول. هنا بنخزن سرعة كل تشغيل
وناخد وسيط آخر 5 تشغيلات، عشان تشغيل غريب واحد مايحركش التقدير.

السرعة دي صفة الصوت مش صفة المشروع: ar-SA-HamedNeural بـ -8% بتمشي 87 كلمة في
الدقيقة، وصوت تاني بيمشي 101. فكل قياس بيتخزن مع الصوت والسرعة اللي اتقاس
عليهم، والتقدير بياخد بس القياسات اللي على نفس الصوت ونفس السرعة. القياسات
القديمة اللي ملهاش صوت بتفضل مقروءة بس مابتتطابقش مع أي صوت، فمابتلوّثش
المتوسط الجديد.

لو حد ثبّت voice_wpm في الإعدادات، القيمة دي هي اللي تكسب.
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


def _norm_rate(rate):
    """شكل واحد للسرعة: -8 و -8% و -8.0% كلهم -8%."""
    s = str(rate if rate is not None else "").strip().replace(" ", "")
    if not s:
        return ""
    if s.endswith("%"):
        s = s[:-1]
    try:
        return "%+d%%" % int(round(float(s)))
    except ValueError:
        return s


def current_voice(cfg=None):
    """(الصوت، السرعة) اللي الإعدادات بتستخدمهم دلوقتي."""
    cfg = config.CFG if cfg is None else cfg
    provider = str(cfg.get("tts_provider") or "azure").strip().lower()
    if provider == "azure":
        voice = cfg.get("azure_voice") or cfg.get("voice") or ""
    else:
        voice = cfg.get("voice") or cfg.get("azure_voice") or ""
    rate = cfg.get("voice_rate")
    if rate is None or str(rate).strip() == "":
        rate = cfg.get("tts_rate")
    return str(voice or "").strip(), str(rate if rate is not None else "").strip()


def load(base=None):
    """[{wpm, date, voice, rate}] من الأحدث للأقدم."""
    try:
        with open(history_path(base), encoding="utf-8") as f:
            rows = json.load(f)
    except Exception:
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        try:
            wpm = float(r.get("wpm"))
        except (TypeError, ValueError):
            continue
        if wpm <= 0:
            continue
        out.append({"wpm": round(wpm, 1),
                    "date": str(r.get("date") or ""),
                    "voice": str(r.get("voice") or "").strip(),
                    "rate": str(r.get("rate") or "").strip()})
    return out


def matching(rows, voice, rate):
    """القياسات اللي على نفس الصوت ونفس السرعة بس (اللي بلا صوت مابتتطابقش)."""
    if not voice:
        return []
    want = _norm_rate(rate)
    return [r for r in rows
            if r.get("voice") and str(r["voice"]).lower() == voice.lower()
            and _norm_rate(r.get("rate")) == want]


def record(wpm, base=None, when=None, voice=None, rate=None, cfg=None):
    """يسجّل سرعة التشغيل ده مع الصوت والسرعة والتاريخ، وبيرجع المخزون أو None."""
    try:
        wpm = round(float(wpm), 1)
    except (TypeError, ValueError):
        return None
    if wpm <= 0:
        return None
    if voice is None or rate is None:
        if cfg is None:
            v, r = "", ""
        else:
            v, r = current_voice(cfg)
        voice = v if voice is None else voice
        rate = r if rate is None else rate
    rows = load(base)
    rows.insert(0, {"wpm": wpm,
                    "date": when or time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "voice": str(voice or "").strip(),
                    "rate": str(rate or "").strip()})
    path = history_path(base)
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows[:KEEP], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        print("PACE: could not save (%r)" % (e,), flush=True)
    return wpm


def median_wpm(rows=None, window=WINDOW, base=None):
    """وسيط آخر window تشغيلات، أو 0 لو مفيش قياسات."""
    values = [float(r["wpm"]) for r in (rows if rows is not None else load(base))[:window]]
    return round(statistics.median(values), 1) if values else 0.0


def resolve(cfg=None, base=None):
    """(wpm, source, rows). المصدر: config أو median أو latest أو default."""
    cfg = config.CFG if cfg is None else cfg
    try:
        pinned = float(cfg.get("voice_wpm") or 0)
    except (TypeError, ValueError):
        pinned = 0.0
    rows = load(base)
    # القيمة اللي apply كتبها مش «تثبيت من الإعدادات»: لو لقيناها بنعيد الحساب
    if pinned > 0 and not cfg.get("_pace_wpm_applied"):
        return pinned, "config", rows
    voice, rate = current_voice(cfg)
    same = matching(rows, voice, rate)
    if same:
        med = median_wpm(same)
        if med > 0:
            return med, "median", same
    if rows:
        # مفيش قياس على الصوت الحالي: أحدث قياس هو أفضل تقدير متاح، واللوج بيقول كده
        return rows[0]["wpm"], "latest", rows
    return DEFAULT_WPM, "default", rows


def log_line(wpm, source, rows, cfg=None):
    voice, rate = current_voice(cfg)
    tags = ", ".join(p for p in (voice, rate) if p) or "the current voice"
    at = ("%s at %s" % (voice, rate)) if (voice and rate) else (voice or "the current voice")
    if source == "config":
        return "PACE: %g wpm (config voice_wpm pins it)" % wpm
    if source == "median":
        n = min(len(rows), WINDOW)
        return ("PACE: %g wpm from %d sample%s (%s)"
                % (wpm, n, "" if n == 1 else "s", tags))
    if source == "latest":
        return ("PACE: no history for %s, using %g wpm from the latest sample"
                % (at, wpm))
    return ("PACE: %g wpm (no measured pace yet, config default %.0f)"
            % (wpm, DEFAULT_WPM))


def apply(cfg=None, base=None, log=print):
    """يحل السرعة ويكتبها في cfg، عشان كل المراحل تستخدم نفس الرقم."""
    cfg = config.CFG if cfg is None else cfg
    wpm, source, rows = resolve(cfg, base)
    if source != "config":
        cfg["voice_wpm"] = wpm
        cfg["_pace_wpm_applied"] = True
    log(log_line(wpm, source, rows, cfg))
    return wpm
