"""فرض الطول: قياس الصوت الفعلي بعد مرحلة الصوت، وتوسيع لحد عدد محاولات.

المشكلة اللي بيمنعها: السكربت بيتكتب بعدد كلمات مقدّر، ولو الصوت طلع أسرع من
التقدير الفيديو بيطلع أقصر من الدقايق المطلوبة من غير ما حد ياخد باله. هنا
بنقيس مدد mp3 الحقيقية، وبنطلب من Gemini تطويل المشاهد القصيرة بنفس المعلومات،
وبنعيد الصوت للمشاهد دي بس، وبنكرر لحد ما التعليق يبقى جوّه length_tolerance من
الهدف أو لحد length_expand_passes محاولات - والحلقة بتوقف فورًا لو محاولة
ما غيّرتش حاجة. وفي الآخر الهدف اللي التحقق بيقيس عليه بيتبني من الصوت اللي
اتقاس فعلًا + هوامش المقدمة والخاتمة، مش من كلمات ÷ ثابت، عشان الفيديو مايفشلش
عشان هدف مش ممكن الوصول له أصلًا.
"""
import os

from autovideo import config
from autovideo.errors import PermanentError, QuotaStop
from autovideo.pipeline import pace
from autovideo.media.audio import duration as mp3_duration
from autovideo.script import religious, writer

DEFAULT_TOLERANCE = 0.03   # فرق مقبول بين التعليق والهدف قبل ما نعتبره خلص
DEFAULT_OVERSHOOT = 1.15   # السقف الصارم: 15% فوق الطول المطلوب
DEFAULT_OVER_TOLERANCE = 0.10  # فرق مقبول فوق الهدف (10%) قبل السقف
SHORT_RATIO = 0.92   # المشهد القصير عن نصيبه بالنسبة دي هو اللي يتطوّل
# أقل من النسبة دي من الهدف = فيديو قصير، والبناء بيقف. كان بيعدّي بسطر في
# اللوج، والفيديو اللي طلع دقيقتين من تلاتة ونص هو اللي خلّى الشرط ده إلزامي.
# ٧٠٪ أرضية مقصودة (قرار صاحب المشروع): فيديو ٢:٣٠ بينشر أحسن من مفيش فيديو،
# والفرق بيتسجل في اللوج بدل ما يوقف البناء.
DEFAULT_ACCEPT_SHARE = 0.70


def _tolerance(cfg):
    """الفرق المقبول بين التعليق والهدف (length_tolerance، افتراضي 3%)."""
    try:
        tol = float(cfg.get("length_tolerance", DEFAULT_TOLERANCE))
    except (TypeError, ValueError):
        tol = DEFAULT_TOLERANCE
    return min(max(tol, 0.0), 0.2)


def _accept_share(cfg):
    """أقل نسبة مقبولة من الهدف (length_accept_share، افتراضي 90%)."""
    try:
        v = float(cfg.get("length_accept_share", DEFAULT_ACCEPT_SHARE))
    except (TypeError, ValueError):
        v = DEFAULT_ACCEPT_SHARE
    return min(max(v, 0.0), 1.0)


def short_allowed(cfg):
    """الخروج الصريح من بوابة القِصر (allow_short_video، مقفول افتراضيًا)."""
    return bool(cfg.get("allow_short_video", False))


def check_accept(job, work=None, target=0.0, cfg=None, log=print):
    """التعليق النهائي أقل من النسبة المقبولة = PermanentError، إلا لو مسموح.

    بيرجع True لو عدّى. الرسالة بتسمّي الرقمين (اللي اتطلع واللي كان مطلوب)
    عشان السبب يبان من غير ما حد يفتح اللوج كله.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if target <= 0:
        return True
    total = audio_total(job, work)
    share = total / target if target else 0.0
    floor = _accept_share(cfg)
    over = _over_tolerance(cfg)
    if share > 1.0 + over:
        # السقف بيتحرس هنا كمان مش في VERIFY بس: تشغيل طويل بيتقفل بعد تلات
        # دقايق بأرقامه، بدل ما ياخد عشر دقايق ويسقط في الآخر.
        raise PermanentError(
            "الفيديو طويل: التعليق %.0fs من هدف %.0fs (%.0f%%، والحد الأقصى %.0f%%) - "
            "البناء وقف بدل ما يعمل فيديو أطول من اللي اتحسب. "
            "لو الطول مقصود: ارفع length_over_tolerance"
            % (total, target, share * 100, (1.0 + over) * 100))
    if share >= floor:
        log("LENGTH accept: narration %.1fs is %.0f%% of the %.0fs target "
            "(floor %.0f%%)" % (total, share * 100, target, floor * 100), flush=True)
        return True
    if short_allowed(cfg):
        log("LENGTH accept: narration %.1fs is only %.0f%% of the %.0fs target, under "
            "the %.0f%% floor - allowed by allow_short_video"
            % (total, share * 100, target, floor * 100), flush=True)
        return True
    raise PermanentError(
        "الفيديو قصير: التعليق %.0fs من هدف %.0fs (%.0f%%، والحد الأدنى %.0f%%) - "
        "البناء وقف بدل ما ينشر فيديو ناقص. لو القِصر مقصود: allow_short_video=true"
        % (total, target, share * 100, floor * 100))


def within_tolerance(share, tol):
    """هل التعليق جوّه التفاوت المقبول من الهدف؟ في الاتجاهين.

    الاتجاه الواحد كان بيقبل تعليق 169% من الهدف ويقول «within 3%»، والتوسيع
    كان بيكمل لحد ما الفيديو يطلع أطول من المطلوب بالضعف.
    """
    return (1.0 - tol) <= share <= (1.0 + tol)


def _over_tolerance(cfg):
    """الفرق المقبول فوق الطول المطلوب (length_over_tolerance، افتراضي 10%).

    3:43 لفيديو مطلوب 3:30 مش عيب: 106% بتكمل، والسقف الصارم بعيد (115%).
    """
    try:
        v = float(cfg.get("length_over_tolerance", DEFAULT_OVER_TOLERANCE))
    except (TypeError, ValueError):
        v = DEFAULT_OVER_TOLERANCE
    return min(max(v, 0.0), 0.5)


def _overshoot(cfg):
    """أقصى نسبة مسموحة فوق الطول المطلوب (length_overshoot_max، افتراضي 1.05)."""
    try:
        v = float(cfg.get("length_overshoot_max", DEFAULT_OVERSHOOT))
    except (TypeError, ValueError):
        v = DEFAULT_OVERSHOOT
    return min(max(v, 1.0), 2.0)


def _requested_secs(job, target=0.0):
    """الطول اللي المستخدم طلبه بالثواني (مش هدف الهامش)."""
    try:
        req = float((job or {}).get("requested_secs") or 0)
    except (TypeError, ValueError):
        req = 0.0
    return req if req > 0 else float(target or 0)


# أقل عدد مشاهد مسموح بعد القص. المقدمة وبداية القصة هي اللي بتشد المشاهد،
# فالقص من الآخر؛ ولو القص هيوصّل لأقل من العدد ده البناء بيقف ويقول الأرقام.
MIN_SCENES = 5


def _passes(cfg):
    """أقصى عدد محاولات توسيع بعد الصوت (length_expand_passes، افتراضي 2)."""
    try:
        n = int(cfg.get("length_expand_passes", 2))
    except (TypeError, ValueError):
        n = 2
    return max(0, min(5, n))


def audio_total(job, work=None):
    """مجموع مدد التعليق الفعلية (mp3) لكل المشاهد."""
    work = work or config.WORK
    total = 0.0
    for i in range(len(job.get("scenes") or [])):
        try:
            total += mp3_duration(os.path.join(work, "%d.mp3" % i))
        except Exception:
            pass
    return total


DEFAULT_MIN_FILL = 0.80
# أقل نسبة من الهدف بنعتبرها «فيديو قصير» ونقولها في اللوج صريحة.
DEFAULT_ACCEPT_SHARE = 0.8


def _words(scenes):
    return sum(len(str(sc.get("narration") or sc.get("tts") or "").split())
               for sc in scenes or [])


def _spoken_words(scenes):
    """كلمات النص اللي بيتنطق فعلاً: المشكّل (tts) لو موجود، وإلا التعليق.

    الصوت بيتعمل من tts، فعدّ التعليق بيدي سرعة مختلفة عن الحقيقة لما التشكيل
    بيغيّر عدد الكلمات (وده مسموح لحد 20% في مرحلة التشكيل).
    """
    return sum(len(str(sc.get("tts") or sc.get("narration") or "").split())
               for sc in scenes or [])


def _texts(scenes):
    """نص كل مشهد زي ما بيتنطق: المشكّل لو موجود."""
    return [str(sc.get("tts") or sc.get("narration") or "") for sc in scenes or []]


def achievable_secs(scenes, cfg=None):
    """أطول فيديو الكلام الحالي يقدر يملاه بنفس السرعة والمشاهد."""
    cfg = config.CFG if cfg is None else cfg
    n = len(scenes or [])
    if not n:
        return 0.0
    try:
        intro = float(cfg.get("intro_sec", 2.0) or 0)
        outro = float(cfg.get("outro_sec", 2.5) or 0)
    except (TypeError, ValueError):
        intro, outro = 2.0, 2.5
    speech = pace.text_secs(_texts(scenes), cfg)
    return speech + 0.4 * n + intro + outro - 0.5 * n


def fit_target(scenes, requested, cfg=None, shrink=0.0):
    """يظبط هدف الطول على اللي النص بيقدر يملاه، ويقف لو مش قادر خالص.

    لو التدقيق قلّل النص (shrink > 0) بنبني الهدف من الكلام اللي فضل بدل ما
    نمدّ النص بتفاصيل جديدة. لو اللي فضل مش قادر يملأ 80% من الطول المطلوب،
    البناء بيقف برسالة واضحة بدل فيديو أقصر من غير ما حد ياخد باله.
    """
    cfg = config.CFG if cfg is None else cfg
    if requested <= 0:
        return requested
    ach = achievable_secs(scenes, cfg)
    try:
        min_fill = float(cfg.get("fact_check_min_fill", DEFAULT_MIN_FILL))
    except (TypeError, ValueError):
        min_fill = DEFAULT_MIN_FILL
    if shrink < 0.02:
        # مفيش نقص من التدقيق: الهدف زي ما هو، ومرحلة الطول بتوسّع لو احتاجت
        return requested
    if ach < requested * min_fill:
        raise PermanentError(
            "النص مش كافي لطول الفيديو: يقدر يملأ %.0f ثانية من %.0f مطلوبة (أقل من %.0f%%)"
            % (ach, requested, min_fill * 100))
    if ach < requested * 0.98:
        print("LENGTH target rebuilt from the text: %.0fs instead of %.0fs (shrink %.0f%%)"
              % (ach, requested, shrink * 100), flush=True)
        return round(ach)
    return requested


def _wpm(cfg):
    try:
        wpm = float(cfg.get("voice_wpm", 100) or 100)
    except (TypeError, ValueError):
        wpm = 100.0
    return wpm if wpm > 0 else 100.0


def short_scenes(job, work=None, target=0.0, cfg=None):
    """{index: كلمات مطلوبة} للمشاهد اللي أطول من نصيبها."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    n = len(job.get("scenes") or [])
    if not n or target <= 0:
        return {}
    per = target / float(n)
    out = {}
    for i in range(n):
        try:
            d = mp3_duration(os.path.join(work, "%d.mp3" % i))
        except Exception:
            continue
        if d < per * SHORT_RATIO:
            out[i] = max(12, pace.secs_to_words(per, cfg))
    return out


def overhead(job, cfg=None):
    """الفارق بين مدة الفيديو النهائي ومجموع التعليق.

    كل مقطع مشهد = الصوت + 0.4 ثانية ذيل، والمقدمة والخاتمة بيدخلوا بمدتهم،
    وكل انتقال بياكل 0.5 ثانية (xfade/acrossfade). دي نفس أرقام concat_parts،
    فمجموع التعليق + الهوامش دي = مدة الفيديو المتوقعة.
    """
    cfg = config.CFG if cfg is None else cfg
    n = len(job.get("scenes") or [])
    if not n:
        return 0.0, {}
    try:
        if cfg.get("gen_intro", True):
            intro = float(cfg.get("intro_sec", 2.0) or 0)
            outro = float(cfg.get("outro_sec", 2.5) or 0)
        else:
            intro = outro = 0.0
    except (TypeError, ValueError):
        intro, outro = 2.0, 2.5
    parts = n + (1 if intro else 0) + (1 if outro else 0)
    tails = 0.4 * n
    fades = 0.5 * max(0, parts - 1)
    bits = {"tails": tails, "intro": intro, "outro": outro, "fades": fades}
    return tails + intro + outro - fades, bits


def measured_target(job, work=None, requested=0.0, cfg=None):
    """هدف الطول من الصوت اللي اتقاس فعلًا، وبيطبع كمان سرعة الصوت الحقيقية.

    مابيرفعش الهدف فوق الطول اللي المستخدم طلبه: لو التعليق أطول من المطلوب،
    الهدف بيفضل المطلوب عشان الفيديو الطويل يفضل بيقع في التحقق.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    total = audio_total(job, work)
    if total <= 0:
        return requested
    over, bits = overhead(job, cfg)
    meas = total + over
    print("LENGTH target from measured audio: %.0fs (narration %.1fs + %.1fs overhead: "
          "%.1fs clip tails + %.1fs intro/outro - %.1fs crossfades)"
          % (meas, total, over, bits["tails"], bits["intro"] + bits["outro"],
             bits["fades"]), flush=True)
    texts = _texts(job.get("scenes") or [])
    stats = pace.text_stats(texts, cfg)
    predicted = pace.text_secs(texts, cfg)
    print("LENGTH model: %d chars, %d words, %d stops, %d commas = %.1fs predicted; "
          "measured %.1fs (%+.0f%%)"
          % (stats["chars"], stats["words"], stats["stops"], stats["commas"],
             predicted, total,
             (total / predicted - 1) * 100 if predicted else 0), flush=True)
    # فارق الموديل: تنبؤ التعليق مقابل التعليق اللي اتقاس. ده اللي بيتقارن
    # بـ5 ثواني في VERIFY، مش الفيديو مقابل هدفه.
    if predicted > 0:
        model_res = abs(total - predicted)
        try:
            job["model_residual"] = round(model_res, 1)
        except (TypeError, AttributeError):
            pass
        if model_res > 5.0:
            print("LENGTH model residual: %.1fs (predicted %.1fs vs measured %.1fs) "
                  "MEASUREMENT FAILURE - the pace model is off, the target stays "
                  "unproven" % (model_res, predicted, total), flush=True)
    counted = _words(job.get("scenes") or [])
    spoken = _spoken_words(job.get("scenes") or [])
    wpm = spoken / total * 60.0
    # الرقم ده هو اللي بيتخزن ويتستخدم كسرعة في التشغيل اللي بعده
    job["measured_wpm"] = round(wpm, 1)
    print("PACE: %d words counted, %d spoken, %.1fs = %.0f wpm (voice_wpm used: %.0f)"
          % (counted, spoken, total, wpm, _wpm(cfg)), flush=True)
    if requested and requested > 0 and meas > requested:
        print("LENGTH: measured %.0fs is above the requested %.0fs - keeping the "
              "requested so an over-long video still fails" % (meas, requested),
              flush=True)
        return float(requested)
    return round(meas, 1)


def trim(job, work=None, target=0.0, cfg=None):
    """يقص آخر المشاهد لحد ما التعليق يدخل جوّه الحد الصارم فوق الهدف.

    تشغيل 141: التعليق طلع 268.3 ثانية من هدف 210 (128%)، فالحارس وقف البناء
    بدل ما ينشر فيديو طويل. القص من الآخر بيسيب المقدمة وبداية القصة زي ما هي،
    وبيسقط آخر المشاهد بصوتها، وبيرجع عدد اللي اتشال. لو القص وقف عند
    MIN_SCENES والتعليق لسه فوق الحد، البيرجع الرقم برضه والنداء اللي فوق بيقف
    بالرسالة القديمة.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    scenes = job.get("scenes") or []
    if target <= 0 or not scenes:
        return 0
    over = _over_tolerance(cfg)
    start_total = audio_total(job, work)
    start_n = len(scenes)
    total = start_total
    dropped = []
    while len(scenes) > MIN_SCENES and total / target > 1.0 + over:
        i = len(scenes) - 1
        try:
            d = mp3_duration(os.path.join(work, "%d.mp3" % i))
        except Exception:
            d = 0.0
        scenes.pop()
        dropped.append(i + 1)
        before = total
        total = max(0.0, total - d)
        print("LENGTH trim: dropped scene %d (%.1fs) - narration was %.1fs (%.0f%% of the "
              "%.0fs target); now %.1fs (%.0f%%) with %d scenes"
              % (i + 1, d, before, before / target * 100, target, total,
                 total / target * 100, len(scenes)), flush=True)
    if dropped:
        job["length_trim"] = {"dropped_scenes": dropped, "scenes_before": start_n,
                              "scenes_after": len(scenes),
                              "secs_before": round(start_total, 1),
                              "secs_after": round(total, 1)}
        print("LENGTH trim: dropped %d of %d scenes (kept %d), narration %.1fs -> %.1fs "
              "(target %.0fs, hard limit %.0f%%)"
              % (len(dropped), start_n, len(scenes), start_total, total, target,
                 (1.0 + over) * 100), flush=True)
        if total / target > 1.0 + over:
            print("LENGTH trim: stopped at the %d-scene floor - still %.0f%% of the %.0fs "
                  "target, so the build cannot trim further"
                  % (MIN_SCENES, total / target * 100, target), flush=True)
    return len(dropped)


def enforce(job, work=None, target=0.0, cfg=None, gemini_fn=None, audio_fn=None):
    """يوسّع لحد length_expand_passes محاولات، وبيرجع True لو الكلام اتغيّر.

    audio_fn(betweeen passes) بتعيد صوت المشاهد اللي اتغيّرت بس، عشان القياس
    الجاي يبقى على الصوت الجديد مش القديم.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if target <= 0:
        print("LENGTH: no target set, skipped", flush=True)
        return False
    tol = _tolerance(cfg)
    over_tol = _over_tolerance(cfg)
    overshoot = _overshoot(cfg)
    req = _requested_secs(job, target)
    ceil = req * overshoot if req > 0 else 0.0
    changed = False
    for p in range(1, _passes(cfg) + 1):
        total = audio_total(job, work)
        share = total / target if target else 0.0
        if within_tolerance(share, tol):
            print("LENGTH ok: narration %.1fs vs target %.0fs (%.0f%%) within %.0f%% both ways"
                  % (total, target, share * 100, tol * 100), flush=True)
            return changed
        if share > 1.0 + over_tol:
            print("LENGTH over: narration %.1fs is %.0f%% of the %.0fs target - over the "
                  "%.0f%% tolerance (hard limit %.0f%%), not expanding"
                  % (total, share * 100, target, over_tol * 100,
                     (overshoot - 1.0) * 100), flush=True)
            if trim(job, work, target, cfg):
                total = audio_total(job, work)
                share = total / target if target else 0.0
                if share <= 1.0 + over_tol:
                    print("LENGTH trim ok: narration %.1fs is %.0f%% of the %.0fs target - "
                          "inside the %.0f%% hard limit, continuing"
                          % (total, share * 100, target, over_tol * 100), flush=True)
                    return True
            if ceil and total >= ceil:
                raise PermanentError(
                    "التعليق أطول من الطول المطلوب: %.0fs مقابل %.0fs (%.0f%% من الهدف)، "
                    "والحد الأقصى %.0f%% - والقص من الآخر وقف عند %d مشاهد "
                    "- البناء وقف بدل ما ينشر فيديو أطول من المطلوب"
                    % (total, req, share * 100, (overshoot - 1.0) * 100, MIN_SCENES))
            return changed
        if share > 1.0 + tol:
            # فوق التفاوت الضيق بس جوّه السماح: مش عيب، والفيديو بيكمل
            print("LENGTH over: narration %.0fs is %.0f%% of the %.0fs target - "
                  "within the %.0f%% tolerance, continuing"
                  % (total, share * 100, target, over_tol * 100), flush=True)
            return changed
        if req and total > req:
            # أطول من اللي المستخدم طلبه أصلاً: التوسيع هيزوّد الطول مش هيظبطه
            print("LENGTH: pass skipped, narration already above the requested duration "
                  "(%.1fs of %.0fs)" % (total, req), flush=True)
            return changed
        if not expand(job, work, target, cfg, gemini_fn=gemini_fn, max_total=ceil):
            print("LENGTH: pass %d expanded nothing, stopping at %.1fs of %.0fs"
                  % (p, total, target), flush=True)
            note_short(job, total, target, cfg)
            return changed
        changed = True
        if audio_fn is not None:
            audio_fn()
        total = audio_total(job, work)
        print("LENGTH pass %d: narration %.1fs vs target %.0fs (%.0f%%)"
              % (p, total, target, (total / target) * 100 if target else 0.0), flush=True)
    return changed


def note_short(job, total, target, cfg=None):
    """يقول بالواضح إن الفيديو أقصر من اللي الإعدادات طلبته.

    اللي كان بيحصل (تشغيل 69): الهدف 210 ثانية، والتوسيع رجع "nothing usable"
    مرتين، والفيديو طلع 120 ثانية، واللوج عدّاها على إنها SUCCESS من غير أي
    سطر يقول إن ده مش الطول المطلوب. السطر ده مرة واحدة، وبيتخزن في المهمة
    عشان سطر RESULT في الآخر يقوله كمان.
    """
    try:
        total = float(total)
        target = float(target)
    except (TypeError, ValueError):
        return
    if target <= 0:
        return
    share = total / target
    try:
        floor = float((cfg or {}).get("length_accept_share", DEFAULT_ACCEPT_SHARE))
    except (TypeError, ValueError):
        floor = DEFAULT_ACCEPT_SHARE
    if share >= floor:
        return
    print("LENGTH: SHORT VIDEO - %.1fs of the %.0fs target (%.0f%%): the expansion "
          "passes had nothing usable left, so the video is shorter than the "
          "configuration asked for" % (total, target, share * 100), flush=True)
    job["short_video"] = {"secs": round(total, 1), "target": round(target, 1),
                          "share": round(share, 3), "cause": "expansion gave up"}


def expand(job, work=None, target=0.0, cfg=None, gemini_fn=None, max_total=0.0):
    """محاولة توسيع واحدة. بيرجع True لو اتغيّر كلام وناقص نعيد الصوت."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    total = audio_total(job, work)
    if target <= 0:
        print("LENGTH: no target set, skipped", flush=True)
        return False
    share = total / target
    if share >= 1.0 - _tolerance(cfg):
        print("LENGTH ok: narration %.1fs vs target %.0fs (%.0f%%)"
              % (total, target, share * 100), flush=True)
        return False
    todo = short_scenes(job, work, target, cfg)
    print("LENGTH short: narration %.1fs vs target %.0fs (%.0f%%) - "
          "expansion pass on %d scenes"
          % (total, target, share * 100, len(todo)), flush=True)
    if not todo:
        print("LENGTH: no scene is short on its own, leaving as is", flush=True)
        return False
    scenes = job.get("scenes") or []
    texts = [str(sc.get("narration") or sc.get("tts") or "") for sc in scenes]
    try:
        new = writer.expand_scenes(texts, todo, gemini_fn=gemini_fn, cfg=cfg)
    except QuotaStop:
        # الكوتة خلصت بعد ما الصوت اتعمل خلاص: بنسيب الفيديو باللي معاه بدل ما
        # نضيع الشغل كله. النقص بيبان في اللوج وسطر الطول.
        print("QUOTA: length expansion skipped, keeping the narration at %.1fs of %.0fs"
              % (total, target), flush=True)
        return False
    except PermanentError:
        raise
    except Exception as e:
        print("LENGTH expansion failed, keeping the video as is:", repr(e)[:150],
              flush=True)
        return False
    if not new:
        print("LENGTH: expansion returned nothing usable", flush=True)
        return False
    # التوسيع بيغيّر النص، فلازم يعدّي الحارس الشرعي قبل ما يتطبق.
    # نفس سياسة حارس new_job: المحتوى المخالف مايتنشرش، والبناء بيكمل. هنا
    # «إسقاط المشهد» معناه إرجاع نصه القديم (اللي عدّى الحارس خلاص)، لأن
    # حذف مشهد في المرحلة دي بيزحزح أرقام ملفات كل المشاهد اللي بعده.
    accepted, reverted = {}, []
    for i, text in sorted(new.items()):
        issues = religious.issues_in_texts([text])
        if issues:
            reverted.append((i, issues[0]))
        else:
            accepted[i] = text
    if reverted:
        try:
            limit = float(cfg.get("religious_guard_max_dropped_scenes", 0.2))
        except (TypeError, ValueError):
            limit = 0.2
        n = len(job.get("scenes") or [])
        required = [i for i, _ in reverted if (job["scenes"][i] or {}).get("required")]
        if required:
            raise PermanentError("حارس الدقة الشرعية رفض مشهد مطلوب بعد التوسيع: %s"
                                 % " | ".join(x[1]["sentence"][:80] for x in reverted[:3]))
        if len(reverted) >= n or len(reverted) > limit * max(1, n):
            raise PermanentError(
                "حارس الدقة الشرعية: التوسيع أدخل مخالفات في %d مشهد من %d، أكتر من الحد %.0f%%: %s"
                % (len(reverted), n, limit * 100,
                   " | ".join(x[1]["sentence"][:80] for x in reverted[:3])))
        for i, iss in reverted:
            print("LENGTH expansion reverted scene %d (%s): %s"
                  % (i + 1, iss["kind"], iss["sentence"][:80]), flush=True)
        print("LENGTH expansion: %d scene(s) kept as they were, %d expanded"
              % (len(reverted), len(accepted)), flush=True)
    new = accepted
    if not new:
        return False
    # سقف المدة: التوسيع غرضه يوصل للهدف، مش يعدّيه. بنطبّق المشاهد اللي
    # بتفضل تحت السقف بس، والباقي بيترجع زي ما هو.
    if max_total and max_total > 0:
        total = audio_total(job, work)
        wpm = _wpm(cfg)
        kept, projected = {}, total
        for i in sorted(new):
            old_words = len(str(scenes[i].get("narration") or scenes[i].get("tts") or "").split())
            add = (len(new[i].split()) - old_words) / wpm * 60.0
            if projected + add > max_total:
                print("LENGTH: scene %d not expanded, it would push narration to %.0fs "
                      "(ceiling %.0fs)" % (i + 1, projected + add, max_total), flush=True)
                continue
            kept[i] = new[i]
            projected += add
        if len(kept) != len(new):
            print("LENGTH: %d scene(s) trimmed to stay under the requested duration"
                  % (len(new) - len(kept)), flush=True)
        new = kept
        if not new:
            return False
    changed = 0
    for i, text in new.items():
        sc = scenes[i]
        sc["narration"] = text
        sc["tts"] = text
        # الصوت والمقطع القديمين بقوا مش مطابقين للنص الجديد
        for ext in ("mp3", "vtt", "mp4"):
            p = os.path.join(work, "%d.%s" % (i, ext))
            try:
                os.remove(p)
            except OSError:
                pass
        sc["audio"] = False
        sc["clip"] = False
        changed += 1
    print("LENGTH expanded %d/%d scenes" % (changed, len(todo)), flush=True)
    return changed > 0
