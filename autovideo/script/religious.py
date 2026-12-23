"""حارس الدقة الشرعية: القواعد في مكان واحد، وتطبيقها على السيناريو.

كل قواعد المحتوى الديني هنا. لو عايز توقفها، حط في config.json:
    "religious_guard": false
وساعتها القواعد ما بتتضافش للبرومبت وما بتتطبقش على السيناريو.

القواعد:
1. مفيش حديث مختلق، ومفيش نسبة حديث غير مشهور للنبي ﷺ.
2. مفيش فتوى ولا حكم في مسألة خلافية.
3. مفيش كلام في الغيب إلا بنص قرآني أو حديث صحيح مشهور.
4. أي حديث بيتنقل لازم يتذكر مصدره، وأي آية بتتذكر بالسورة والآية.
5. لو الحديث مش متأكد من صحته، يتشال خالص بدل ما يتكتب بصيغة متشككة.

الكشف بيعتمد على بنية النقل، مش على وجود كلمة: «مسلم» و«أحمد» و«صحيح» كلمات
عادية في أي نص، وكانت بتعدّي أي حديث من غير مصدر. القاعدة الحالية:
- جملة فيها فعل نقل (قال/روى/كان/أمر/نهى...) وفيها ذكر للنبي أو ﷺ = نقل،
  سواء جه بعده نقطتين أو «إن» أو كمل على طول.
- أو جملة بتستشهد بحديث بصيغته (في الحديث: / الحديث أن / روى فلان).
- أو جملة فيها «قال تعالى» أو «﴿» = نقل آية.
والنقل ده محتاج مصدر بصيغة مصدر حقيقية: «رواه البخاري»، «صحيح مسلم»،
«متفق عليه»، «سنن الترمذي»، «مسند أحمد»، أو «سورة كذا» + رقم الآية.
الكلمة لوحدها مش مصدر: «المسلم أخو المسلم» مش استشهاد، و«صحيح أن الماء يغلي»
مش مصدر.
"""
import re

from autovideo import config
from autovideo.errors import PermanentError

RULES = (
    "قواعد الدقة الشرعية (إلزامية، وتقدّم على أي تعليمات تانية في الشكل):\n"
    "1) لا تختلق حديثا ولا تنسب حديثا غير مشهور إلى النبي ﷺ.\n"
    "2) لا تفتِ ولا تحكم في مسألة خلافية بين أهل العلم؛ لو لازم تذكرها، "
    "قل إن فيها خلافا من غير ترجيح.\n"
    "3) لا تتكلم في الغيب إلا بما ورد صريحا في القرآن أو في حديث صحيح مشهور.\n"
    "4) أي حديث تنقله اذكر مصدره (البخاري، مسلم، الترمذي، أبو داود، النسائي، "
    "ابن ماجه، أحمد، الموطأ، متفق عليه)، وأي آية اذكر اسم السورة ورقم الآية.\n"
    "5) لو مش متأكد من صحة حديث فاتركه ولا تذكره بصيغة متشككة.\n"
    "6) لا تنسب قولا لصحابي أو عالم بدون مصدر."
)

# ---------- بنية النقل ----------
# ذكر النبي ﷺ بأي صيغة شائعة.
_PROPHET = (r"(?:رسول\s+الله|النبي(?:\s+ﷺ)?|النبي\s+محمد|ﷺ|"
            r"صلى\s+الله\s+عليه\s+وسلم|الرسول\s+الكريم)")
# إطار النقل: فعل قول/رواية، أو صيغة استشهاد صريحة.
# «أخرجه/نقل/ذكر» لوحدها مش إطار: «أخرجه للناس» كلام عن كتاب، مش نسبة حديث.
_REPORT = (r"(?:قال|قالت|يقول|تقول|روى|يروي|رُوي|روت|حدث|يحدث|"
           r"كان|كانت|أمر|نهى|أوصى|علّم|دعا)")
_COLLECTOR = (r"(?:ال)?(?:بخاري|مسلم|الترمذي|أبو\s*داود|أبوداود|النسائي|"
              r"ابن\s*ماجه|أحمد|مالك|الدارمي|الحاكم|الطيالسي)")
_BOOK = r"(?:صحيح|سنن|مسند|موطأ|جامع)"

# نقل حديث أو أثر: فعل نقل + ذكر النبي، أو صيغة استشهاد بحديث.
QUOTE_PATTERNS = (
    _REPORT + r"[^.؟!]{0,45}" + _PROPHET,
    _PROPHET + r"[^.؟!]{0,25}(?:قال|يقول|أمر|نهى|أوصى|علّم|دعا)",
    r"الحديث\s*[:«\"]",
    r"الحديث[^.؟!]{0,15}(?:أن|عن)\s",
    r"حديث[^.؟!]{0,10}(?:أن|عن)\s",
)
# مصدر حديث حقيقي: صيغة إسناد، مش كلمة.
SOURCE_PATTERNS = (
    r"(?:رواه|رواهُ|روى|يروي|أخرجه|أخرجهُ|أخرج|عند|في)\s+" + _COLLECTOR,
    _BOOK + r"\s+" + _COLLECTOR,
    r"متفق\s+عليه",
    _COLLECTOR + r"\s+و" + _COLLECTOR,
)
# نقل آية، وشرطها: اسم سورة + رقم.
VERSE_PATTERNS = (
    r"قال\s+تعالى", r"يقول\s+الله", r"قوله\s+تعالى", r"﴿", r"﴾",
)
SURA_RX = r"سورة\s+[^\s،.:؛]{2,}"
DIGIT_RX = r"[\d٠-٩]"
RULING_PATTERNS = (
    r"\bيجوز\b", r"\bلا\s+يجوز\b", r"\bيحرم\b", r"\bحرام\b", r"\bحلال\b",
    r"\bفتوى\b", r"\bالحكم\s+الشرعي\b", r"\bالمذهب\s+ال(?:حنفي|مالكي|شافعي|حنبلي)\b",
)
# أسماء بتتقال في الكلام العادي، وبقت منسوبة للمصادر غلط في النسخة القديمة.
SOURCE_MARKERS = ("البخاري", "مسلم", "الترمذي", "أبو داود", "أبوداود", "النسائي",
                  "ابن ماجه", "أحمد", "الموطأ", "متفق عليه", "صحيح")

_SPLIT = re.compile(r"(?<=[.!؟?])\s+")
_QUOTE_RX = [re.compile(p) for p in QUOTE_PATTERNS]
_SOURCE_RX = [re.compile(p) for p in SOURCE_PATTERNS]
_VERSE_RX = [re.compile(p) for p in VERSE_PATTERNS]
_SURA_RX = re.compile(SURA_RX)
_DIGIT_RX = re.compile(DIGIT_RX)
_RULING_RX = [re.compile(p) for p in RULING_PATTERNS]


def enabled(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    return bool(cfg.get("religious_guard", True))


def prompt_block(cfg=None):
    """النص اللي بيتضاف لبرومبت كتابة السيناريو، أو فاضي لو الحارس مقفول."""
    return RULES if enabled(cfg) else ""


def sentences(text):
    return [s.strip() for s in _SPLIT.split(str(text or "")) if s.strip()]


def has_citation(sentence):
    """فيه مصدر حديث بصيغة إسناد؟ الكلمة لوحدها مش مصدر."""
    return any(rx.search(sentence) for rx in _SOURCE_RX)


def is_hadith_quote(sentence):
    return any(rx.search(sentence) for rx in _QUOTE_RX)


def is_verse_quote(sentence):
    return any(rx.search(sentence) for rx in _VERSE_RX)


def has_verse_ref(sentence):
    return bool(_SURA_RX.search(sentence) and _DIGIT_RX.search(sentence))


def _issue_kind(sentence):
    """نوع المخالفة في الجملة، أو None."""
    if is_hadith_quote(sentence) and not has_citation(sentence):
        return "hadith"
    if is_verse_quote(sentence) and not has_verse_ref(sentence):
        return "verse"
    if any(rx.search(sentence) for rx in _RULING_RX):
        return "ruling"
    return None


def violations(data):
    """قايمة مشاكل: {"scene": رقم, "kind": "hadith"|"verse"|"ruling", "sentence": النص}."""
    out = []
    for i, scene in enumerate((data or {}).get("scenes") or []):
        for s in sentences(scene.get("narration", "")):
            kind = _issue_kind(s)
            if kind:
                out.append({"scene": i, "kind": kind, "sentence": s})
    for field in ("title", "description"):
        for s in sentences((data or {}).get(field, "")):
            kind = _issue_kind(s)
            if kind:
                out.append({"scene": None, "kind": kind, "field": field, "sentence": s})
    return out


def issues_in_texts(texts):
    """مخالفات في نصوص جاهزة (زي نسخة التشكيل اللي بتتقرا بصوت)."""
    out = []
    for i, t in enumerate(texts or []):
        for s in sentences(t):
            kind = _issue_kind(s)
            if kind:
                out.append({"scene": i, "kind": kind, "sentence": s})
    return out


def correction_prompt(data, issues):
    lines = "\n".join("- [%s] %s" % (i["kind"], i["sentence"]) for i in issues[:20])
    scenes = [{"narration": x.get("narration", "")} for x in data.get("scenes") or []]
    return (RULES + "\n\n"
            "النص التالي فيه مخالفات للقواعد دي:\n" + lines + "\n\n"
            "أعد كتابة المشاهد بحيث تتصلح المخالفات: اشيل أي حديث غير مثبت، "
            "واذكر مصدر أي حديث أو آية باقية، واشيل أي فتوى أو ترجيح في مسألة خلافية، "
            "من غير ما تخترع معلومات جديدة ومن غير ما تغيّر عدد المشاهد أو المعنى العام.\n"
            'أعد JSON فقط: {"scenes": [{"narration": "..."}]}\n\n'
            + __import__("json").dumps({"scenes": scenes}, ensure_ascii=False))


def _shape_problem(res, want):
    """إيه الغلط بالظبط في شكل رد التصحيح؟ None معناه الشكل سليم.

    السطر القديم كان بيقول «الشكل غلط» وخلاص، فما كانش يبان الفرق بين
    موديل بيرجع مفتاح ناقص وموديل بيرجع عدد مشاهد غلط أو رد فاضي.
    """
    if not isinstance(res, dict):
        return "top level is %s, not an object" % type(res).__name__
    if "scenes" not in res:
        keys = ", ".join(sorted(str(k) for k in res)[:6]) or "none"
        return "no scenes key (got: %s)" % keys
    scenes = res.get("scenes")
    if not isinstance(scenes, list):
        return "scenes is %s, not a list" % type(scenes).__name__
    if not scenes:
        return "scenes is empty"
    if len(scenes) != want:
        return "got %d scene(s), expected %d" % (len(scenes), want)
    bad = [i for i, x in enumerate(scenes)
           if not isinstance(x, dict) or not str(x.get("narration") or "").strip()]
    if bad:
        return "scene %s has no narration text" % ", ".join(str(i + 1) for i in bad[:4])
    return None


def _report(issues):
    return " | ".join("%s: %s" % (i["kind"], i["sentence"][:90]) for i in issues[:3])


def check_and_fix(data, gemini_fn, cfg=None, log=print):
    """يصلّح المخالفات مرة واحدة بجيميني، وبيرمي لو فضلت مخالفة.

    التصليح الصامت (حذف الجملة) اتشال: الفيديو ما ينفعش يتنشر بنص الحارس
    رفضه، ولا ينفع يتنشر بنص اتعدّل من غير ما حد يشوفه. لو التصليح فشل،
    البناء بيقف برسالة فيها المخالفات.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return data
    issues = violations(data)
    if not issues:
        return data
    log("Religious guard: %d issue(s)" % len(issues))
    fixed = None
    try:
        res = gemini_fn(correction_prompt(data, issues))
        why = _shape_problem(res, len(data.get("scenes") or []))
        if why is None:
            fixed = [str(x["narration"]) for x in res["scenes"]]
        else:
            log("Religious guard: correction response has the wrong shape: %s" % why)
    except (PermanentError,):
        raise
    except Exception as e:
        log("Religious guard: correction call failed: %r" % (e,))
    if fixed is not None:
        trial = {"scenes": [{"narration": t} for t in fixed]}
        left = violations(trial)
        if not left:
            for old, text in zip(data["scenes"], fixed):
                old["narration"] = text
            log("Religious guard: corrected by the model")
            return data
        log("Religious guard: %d issue(s) remain after correction" % len(left))
        issues = left
    return _drop_or_fail(data, issues, cfg, log)


def _strip(text, sentence):
    """يشيل جملة واحدة من نص (للعنوان والوصف، اللي مش ممكن يتشالوا زي المشهد)."""
    keep = [s for s in sentences(text) if s.strip() != sentence.strip()]
    return " ".join(keep).strip()


def _drop_or_fail(data, issues, cfg, log=print):
    """يسقط المشاهد المخالفة ويكمل، ويقف بس لو الإسقاط زاد عن الحد.

    القصة الواحدة اللي فيها حديث بلا مصدر مش سبب لضرب الفيديو كله، لكن لو
    الإسقاط زاد عن نسبة من المشاهد (أو المشهد مطلوب) البناء بيقف.
    """
    scenes = data.get("scenes") or []
    n = len(scenes)
    if not n:
        raise PermanentError("حارس الدقة الشرعية رفض السكربت: مفيش مشاهد")
    # العنوان والوصف: نشيل الجملة المخالفة، مش المشهد
    for v in issues:
        if v.get("scene") is None:
            field = v.get("field")
            if field and isinstance(data.get(field), str):
                data[field] = _strip(data[field], v["sentence"])
    bad = sorted({v["scene"] for v in issues if v.get("scene") is not None})
    if not bad:
        return data
    # تدقيق متخطّى + حارس بيسقط مشاهد = فحصين واقعين في نفس التشغيل، والبناء بيقف
    # بدل ما ينشر فيديو من غير تدقيق ولا حارس.
    if (data or {}).get("fact_check_skipped"):
        raise PermanentError(
            "التدقيق اتخطّى وحارس الدقة الشرعية لقى مخالفات في %d مشهد - البناء وقف"
            % len(bad))
    required = [i for i in bad if (scenes[i] or {}).get("required")]
    if required:
        raise PermanentError("حارس الدقة الشرعية رفض مشهد مطلوب: %s"
                             % _report([v for v in issues if v.get("scene") in required]))
    try:
        limit = float(cfg.get("religious_guard_max_dropped_scenes", 0.2))
    except (TypeError, ValueError):
        limit = 0.2
    if len(bad) >= n:
        raise PermanentError("حارس الدقة الشرعية رفض كل المشاهد: %s" % _report(issues))
    if len(bad) > limit * n:
        raise PermanentError("حارس الدقة الشرعية: %d مشهد مخالف من %d، أكتر من الحد %.0f%%: %s"
                             % (len(bad), n, limit * 100, _report(issues)))
    by_scene = {}
    for v in issues:
        if v.get("scene") is not None:
            by_scene.setdefault(v["scene"], v)
    for i in bad:
        log("Religious guard: dropped scene %d (%s): %s"
            % (i + 1, by_scene[i]["kind"], by_scene[i]["sentence"][:80]))
    drop = set(bad)
    data["scenes"] = [sc for i, sc in enumerate(scenes) if i not in drop]
    data["religious_dropped"] = [i + 1 for i in bad]
    log("Religious guard: %d scene(s) dropped, continuing with %d"
        % (len(bad), len(data["scenes"])))
    return data


def guard_edit(before, after, cfg=None, where="", log=print):
    """مرحلة عدّلت النص: المشهد المخالف يرجع لنصه القديم اللي عدّى الحارس.

    نفس سياسة الإسقاط في check_and_fix: المحتوى المخالف مايتنشرش والبناء
    بيكمل، والوقف بس لو الإصلاح زاد عن الحد أو المشهد مطلوب أو كل المشاهد
    اتغيّرت. بيرجع `after` معدّلة.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return after
    old_scenes = (before or {}).get("scenes") or []
    scenes = (after or {}).get("scenes") or []
    if not scenes:
        return after
    bad = []
    for i, sc in enumerate(scenes):
        for field in ("narration", "tts"):
            for sentence in sentences(sc.get(field) or ""):
                kind = _issue_kind(sentence)
                if kind:
                    bad.append((i, field, kind, sentence))
                    break
            else:
                continue
            break
    if not bad:
        return after
    if (after or {}).get("fact_check_skipped"):
        raise PermanentError(
            "التدقيق اتخطّى و%s رجّع %d مشهد لنصه القديم - البناء وقف"
            % (where or "التعديل", len(bad)))
    try:
        limit = float(cfg.get("religious_guard_max_dropped_scenes", 0.2))
    except (TypeError, ValueError):
        limit = 0.2
    n = len(scenes)
    required = [i for i, _f, _k, _s in bad if (scenes[i] or {}).get("required")]
    if required:
        raise PermanentError("حارس الدقة الشرعية رفض مشهد مطلوب بعد %s: %s"
                             % (where or "التعديل", _report(
                                 [{"kind": k, "sentence": t} for _i, _f, k, t in bad])))
    if len({i for i, _f, _k, _s in bad}) >= n or len(bad) > limit * n:
        raise PermanentError(
            "حارس الدقة الشرعية: %s أدخل مخالفات في %d مشهد من %d، أكتر من الحد %.0f%%: %s"
            % (where or "التعديل", len({i for i, _f, _k, _s in bad}), n, limit * 100,
               _report([{"kind": k, "sentence": t} for _i, _f, k, t in bad])))
    for i, field, kind, sentence in bad:
        old = old_scenes[i] if i < len(old_scenes) else {}
        for f in ("narration", "tts"):
            scenes[i][f] = str(old.get(f) or "")
        log("%s reverted scene %d (%s): %s"
            % (where or "Guard", i + 1, kind, sentence[:80]))
    return after


def verify_or_raise(data, cfg=None, where="", log=print):
    """يرمي لو فيه مخالفة بعد أي تعديل على النص (تدقيق، تشكيل، توسيع).

    النص بيتغير بعد الحارس في تلات مراحل، وكل واحدة لازم تعيد الفحص: النسخة
    المشكّلة (tts) هي اللي بتتقرا بصوت، فتغييرها معناه تغيير اللي بيتنشر.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return data
    issues = []
    for i, sc in enumerate((data or {}).get("scenes") or []):
        for field in ("narration", "tts"):
            for s in sentences(sc.get(field) or ""):
                kind = _issue_kind(s)
                if kind:
                    issues.append({"scene": i, "field": field, "kind": kind,
                                   "sentence": s})
    if issues:
        raise PermanentError("حارس الدقة الشرعية رفض النص بعد %s (%d مخالفة): %s"
                             % (where or "التعديل", len(issues), _report(issues)))
    return data
