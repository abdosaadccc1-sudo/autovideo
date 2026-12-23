"""فرض الطول: قياس الصوت الفعلي بعد مرحلة الصوت، وتوسيع واحد لو الفيديو قصير.

المشكلة اللي بيمنعها: السكربت بيتكتب بعدد كلمات مقدّر، ولو الصوت طلع أسرع من
التقدير الفيديو بيطلع أقصر من الدقايق المطلوبة من غير ما حد ياخد باله. هنا
بنقيس مدد mp3 الحقيقية، ولو المجموع أقل من 92% من الهدف بنطلب من Gemini تطويل
المشاهد القصيرة بنفس المعلومات، وبنعيد الصوت للمشاهد دي بس. محاولة واحدة
بس، مش حلقة، ولو التوسيع ما نفعش البناء بيكمل بالفيديو اللي عنده.
"""
import os

from autovideo import config
from autovideo.errors import PermanentError, QuotaStop
from autovideo.media.audio import duration as mp3_duration
from autovideo.script import religious, writer

MIN_RATIO = 0.92     # أقل من كده يعتبر قصير ويستاهل محاولة توسيع
SHORT_RATIO = 0.92   # المشهد القصير عن نصيبه بالنسبة دي هو اللي يتطوّل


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


def _words(scenes):
    return sum(len(str(sc.get("narration") or sc.get("tts") or "").split())
               for sc in scenes or [])


def achievable_secs(scenes, cfg=None):
    """أطول فيديو الكلام الحالي يقدر يملاه بنفس السرعة والمشاهد."""
    cfg = config.CFG if cfg is None else cfg
    n = len(scenes or [])
    if not n:
        return 0.0
    wpm = _wpm(cfg)
    try:
        intro = float(cfg.get("intro_sec", 2.0) or 0)
        outro = float(cfg.get("outro_sec", 2.5) or 0)
    except (TypeError, ValueError):
        intro, outro = 2.0, 2.5
    return _words(scenes) / wpm * 60.0 + 0.4 * n + intro + outro - 0.5 * n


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
    wpm = _wpm(cfg)
    out = {}
    for i in range(n):
        try:
            d = mp3_duration(os.path.join(work, "%d.mp3" % i))
        except Exception:
            continue
        if d < per * SHORT_RATIO:
            out[i] = max(12, int(round(per / 60.0 * wpm)))
    return out


def expand(job, work=None, target=0.0, cfg=None, gemini_fn=None):
    """محاولة توسيع واحدة. بيرجع True لو اتغيّر كلام وناقص نعيد الصوت."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    total = audio_total(job, work)
    if target <= 0:
        print("LENGTH: no target set, skipped", flush=True)
        return False
    share = total / target
    if share >= MIN_RATIO:
        print("LENGTH ok: narration %.1fs vs target %.0fs (%.0f%%)"
              % (total, target, share * 100), flush=True)
        return False
    todo = short_scenes(job, work, target, cfg)
    print("LENGTH short: narration %.1fs vs target %.0fs (%.0f%%) - "
          "one expansion pass on %d scenes"
          % (total, target, share * 100, len(todo)), flush=True)
    if not todo:
        print("LENGTH: no scene is short on its own, leaving as is", flush=True)
        return False
    scenes = job.get("scenes") or []
    texts = [str(sc.get("narration") or sc.get("tts") or "") for sc in scenes]
    try:
        new = writer.expand_scenes(texts, todo, gemini_fn=gemini_fn, cfg=cfg)
    except (QuotaStop, PermanentError):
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
    print("LENGTH expanded %d/%d scenes (one pass, no retry)" % (changed, len(todo)),
          flush=True)
    return changed > 0
