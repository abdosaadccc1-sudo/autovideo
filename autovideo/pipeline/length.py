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
    # التوسيع بيغيّر النص، فلازم يعدّي الحارس الشرعي قبل ما يتطبق
    trial = {"scenes": [{"narration": new[i], "tts": new[i]} for i in sorted(new)]}
    religious.verify_or_raise(trial, cfg=cfg, where="توسيع المشاهد")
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
