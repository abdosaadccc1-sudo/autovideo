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
import re
import statistics
import time

from autovideo import config

HISTORY_FILE = "pace_history.json"
WINDOW = 5          # آخر 5 تشغيلات
KEEP = 20           # بنحفظ 20 ونستخدم 5
DEFAULT_WPM = 100.0

# موديل مدة التعليق من النص نفسه، بدل «كلمة في الدقيقة» واحدة لكل تشغيل.
# القيم الافتراضية دي مأخوذة من قياس تشغيل حقيقي (#42: 3374 حرف منطوق، 333 كلمة،
# 22 نقطة، 216.8 ثانية)، مش من مقاطع صغيرة: 0.059 ثانية للحرف + 0.87 لكل نقطة
# نهاية + 0.07 لكل فاصلة، على عدّ الحروف اللي الـTTS بيسجله (بالمسافات والتشكيل).
# القياس على مقاطع قصيرة كان بيطلع 0.104 للحرف وضلّل التقدير 39% فوق الحقيقة.
# المعاملات بتتعلم من pace_history.json أول ما يبقى فيه تشغيلات مقاسة.
# الكلمة مش عامل مستقل: طولها ظاهر في الحروف، ولما دخلت في المعادلة طلع
# معاملها قريب من الصفر (وسالب شوية)، فسبناه صفر وواضح هنا عشان يتظبط لو لزم.
COEF = {"chars": 0.059, "words": 0.0, "stops": 0.87, "commas": 0.07}

# متوسطات النص المنطوق (المشكّل، وبنفس حساب الحروف بتاع الـTTS: بالمسافات)،
# للتحويل في الاتجاه التاني (مدة -> كلمات مطلوبة). التشغيل #42: 3374 حرف على
# 333 كلمة = 10.1 حرف للكلمة (التشكيل بيضاعف عدد الحروف تقريبًا).
AVG_CHARS_PER_WORD = 10.1
AVG_STOPS_PER_WORD = 0.0625
AVG_COMMAS_PER_WORD = 0.0833

STOP_RX = re.compile(r"[.!?؟؛:]")
COMMA_RX = re.compile(r"[،,]")

# أول قياس حقيقي من التشغيل #42 (نفس الصوت والسرعة، نص فيه تشكيل): 3374 حرف
# في 216.8 ثانية. الموديل الافتراضي فوقه 60%، فبنستخدم القياس ده كبذرة لحد ما
# التشغيلات الحقيقية تتراكم في pace_history.json.
SEED = {"chars": 3374, "words": 333, "stops": 22, "commas": 0,
        "secs": 216.8, "source": "run #42"}
FIT_WINDOW = 10        # آخر 10 تشغيلات فيها قياس نص
FIT_MIN_FULL = 5       # من 5 تشغيلات نقدر نفصل المعاملات، قبل كده معامل واحد


def history_path(base=None):
    return os.path.join(base or config.BASE, HISTORY_FILE)


def _coef_from(cfg, coef, name):
    """معامل من الإعدادات (تجاوز يدوي) وإلا من المعاملات المتعلمة."""
    try:
        c = (cfg or {}).get("length_model_coef") or {}
        if name in c:
            return float(c[name])
    except (TypeError, ValueError, AttributeError):
        pass
    return coef[name]


def _coef(cfg, name):
    """معامل من الإعدادات (length_model_coef) أو الافتراضي المقاس."""
    try:
        c = (cfg or {}).get("length_model_coef") or {}
        return float(c.get(name, COEF[name]))
    except (TypeError, ValueError, AttributeError):
        return COEF[name]


def pinned_wpm(cfg=None):
    """السرعة لو حد ثبّتها في الإعدادات. صفر معناها: مفيش تثبيت."""
    cfg = config.CFG if cfg is None else cfg
    try:
        v = float(cfg.get("voice_wpm") or 0)
    except (TypeError, ValueError):
        v = 0.0
    # القيمة اللي apply كتبها مش تثبيت من المستخدم
    if v > 0 and not cfg.get("_pace_wpm_applied"):
        return v
    return 0.0


def text_stats(texts, cfg=None):
    """{chars, words, stops, commas} لمجموعة نصوص (كل مشهد نص)."""
    cfg = config.CFG if cfg is None else cfg
    out = {"chars": 0, "words": 0, "stops": 0, "commas": 0}
    for t in texts or []:
        s = str(t or "")
        out["chars"] += len(s)
        out["words"] += len(s.split())
        out["stops"] += len(STOP_RX.findall(s))
        out["commas"] += len(COMMA_RX.findall(s))
    return out


def text_secs(texts, cfg=None, base=None):
    """مدة التعليق المتوقعة للنص ده: بالموديل (متعلم من التاريخ)، أو بالـwpm لو مثبتة."""
    cfg = config.CFG if cfg is None else cfg
    st = text_stats(texts, cfg)
    pin = pinned_wpm(cfg)
    if pin:
        return st["words"] * 60.0 / pin
    coef, _source = fit(cfg, base)
    return sum(_coef_from(cfg, coef, k) * st[k] for k in ("chars", "words", "stops", "commas"))


def _default_secs(st, cfg):
    return sum(COEF[k] * st.get(k, 0) for k in ("chars", "words", "stops", "commas"))


def fit_rows(base=None, cfg=None):
    """صفوف فيها إحصاء نص + ثواني مقاسة، لنفس الصوت والسرعة، الأحدث الأول."""
    cfg = config.CFG if cfg is None else cfg
    voice, rate = current_voice(cfg)
    rows = [r for r in matching(load(base), voice, rate)
            if r.get("secs") and r.get("chars")]
    return rows[:FIT_WINDOW]


def fit(cfg=None, base=None, log=None):
    """(coef, source). المصدر: history أو seed أو default.

    بتشغيل واحد أو اتنين مفيش بيانات تفصل المعاملات، فبنظبط مقياس واحد على
    كل المعاملات (المجموع المقاس ÷ المجموع المتوقع). من FIT_MIN_FULL تشغيل
    بنفصل الحروف والنقط والفواصل بالمربعات الصغرى.
    """
    cfg = config.CFG if cfg is None else cfg
    pin = pinned_wpm(cfg)
    if pin:
        return dict(COEF), "config"
    rows = fit_rows(base, cfg)
    if not rows:
        rows = [dict(SEED)]
        source = "seed"
    else:
        source = "history"
    if len(rows) >= FIT_MIN_FULL:
        keys = ("chars", "stops", "commas")
        A = [[0.0] * len(keys) for _ in keys]
        b = [0.0] * len(keys)
        for r in rows:
            x = [float(r.get(k) or 0) for k in keys]
            for i in range(len(keys)):
                for j in range(len(keys)):
                    A[i][j] += x[i] * x[j]
                b[i] += x[i] * float(r["secs"])
        coef = _solve(A, b)
        if coef and all(v >= 0 for v in coef):
            out = {"chars": coef[0], "words": 0.0, "stops": coef[1], "commas": coef[2]}
            if log:
                log("PACE: %.3f s/char, %.2f s/stop, %.2f s/comma fitted from %d runs"
                    % (out["chars"], out["stops"], out["commas"], len(rows)))
            return out, "history"
    measured = sum(float(r["secs"]) for r in rows)
    predicted = sum(_default_secs(r, cfg) for r in rows)
    scale = measured / predicted if predicted > 0 else 1.0
    out = {k: COEF[k] * scale for k in COEF}
    if log:
        log("PACE: %.3f s/char from %d measured run%s%s; %.3f default not used"
            % (out["chars"], len(rows), "" if len(rows) == 1 else "s",
               " (run #42 seed)" if source == "seed" else "", COEF["chars"]))
    return out, source


def _solve(A, b):
    """حل نظام خطي صغير (جاوس). بيرجع None لو المصفوفة مش قابلة للحل."""
    n = len(A)
    M = [A[i][:] + [b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-9:
            return None
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                for c in range(i, n + 1):
                    M[r][c] -= f * M[i][c]
    return [M[i][n] / M[i][i] for i in range(n)]


def secs_per_word(cfg=None, base=None):
    """ثواني الكلمة المتوسطة حسب الموديل المتعلم (أو التثبيت)."""
    cfg = config.CFG if cfg is None else cfg
    pin = pinned_wpm(cfg)
    if pin:
        return 60.0 / pin
    coef, _source = fit(cfg, base)
    return (_coef_from(cfg, coef, "chars") * AVG_CHARS_PER_WORD
            + _coef_from(cfg, coef, "words")
            + _coef_from(cfg, coef, "stops") * AVG_STOPS_PER_WORD
            + _coef_from(cfg, coef, "commas") * AVG_COMMAS_PER_WORD)


def secs_to_words(secs, cfg=None, base=None):
    """كام كلمة تكفي لمدة معينة، على نص متوسط.

    base بيوجّه قراءة التاريخ: أي حد بيقرا القياسات لازم يقدر يوجّهها لملف
    تاني (الاختبارات بتقرا مجلدها المؤقت مش تاريخ الجهاز).
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        d = float(secs)
    except (TypeError, ValueError):
        return 0
    if d <= 0:
        return 0
    per = secs_per_word(cfg, base)
    return int(round(d / per)) if per > 0 else 0


def model_wpm(cfg=None, base=None):
    """السرعة المكافئة للموديل على نص متوسط. رقم للعرض بس.

    زي secs_to_words: base بيوجّه قراءة التاريخ.
    """
    per = secs_per_word(cfg, base)
    return round(60.0 / per, 1) if per > 0 else DEFAULT_WPM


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
        row = {"wpm": round(wpm, 1),
               "date": str(r.get("date") or ""),
               "voice": str(r.get("voice") or "").strip(),
               "rate": str(r.get("rate") or "").strip()}
        for k in ("chars", "words", "stops", "commas", "secs"):
            if r.get(k) is not None:
                try:
                    row[k] = float(r[k])
                except (TypeError, ValueError):
                    pass
        out.append(row)
    return out


def matching(rows, voice, rate):
    """القياسات اللي على نفس الصوت ونفس السرعة بس (اللي بلا صوت مابتتطابقش)."""
    if not voice:
        return []
    want = _norm_rate(rate)
    return [r for r in rows
            if r.get("voice") and str(r["voice"]).lower() == voice.lower()
            and _norm_rate(r.get("rate")) == want]


def record(wpm, base=None, when=None, voice=None, rate=None, cfg=None,
           texts=None, secs=None):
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
    row = {"wpm": wpm,
           "date": when or time.strftime("%Y-%m-%dT%H:%M:%S"),
           "voice": str(voice or "").strip(),
           "rate": str(rate or "").strip()}
    if texts is not None and secs:
        # إحصاء النص اللي اتقاس عليه الصوت، عشان المعاملات تتعلم من الواقع
        st = text_stats(texts, cfg)
        row.update({"chars": st["chars"], "words": st["words"],
                    "stops": st["stops"], "commas": st["commas"],
                    "secs": round(float(secs), 1)})
    rows.insert(0, row)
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
    """يحسب السرعة المتوقعة ويكتبها في cfg، ويطبع الموديل والتاريخ المقاس.

    التقدير بقى من موديل النص (حروف ونقط وفواصل)، والـwpm بقى رقم عرض: بيتطبع
    مع التاريخ المقاس للمقارنة، ومابيحددش طول السكربت. لو حد ثبّت voice_wpm
    في الإعدادات، التثبيت هو اللي يكسب والموديل بيتوقف.
    """
    cfg = config.CFG if cfg is None else cfg
    pin = pinned_wpm(cfg)
    if pin:
        log("PACE: %g wpm (config voice_wpm pins it - the text model is off)" % pin)
        return pin
    coef, source = fit(cfg, base, log=log)
    wpm = round(60.0 / secs_per_word(cfg, base), 1)
    cfg["voice_wpm"] = wpm
    cfg["_pace_wpm_applied"] = True
    log("PACE: text model %g wpm for average text (%.3f s/char, %.2f s/stop, %.2f s/comma, "
        "source=%s)" % (wpm, coef["chars"], coef["stops"], coef["commas"], source))
    hist, hsource, rows = resolve(cfg, base)
    log(log_line(hist, hsource, rows, cfg))
    return wpm
