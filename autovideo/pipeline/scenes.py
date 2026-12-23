"""المراحل الثلاثة لكل مشهد: الصورة، الصوت، المقطع.

كل مرحلة بتشتغل بالتوازي على المشاهد الناقصة بس، وكل مشهد بينتهي بيتحفظ
فوراً، فلو التشغيل اتقطع مايتعادش الشغل اللي خلص.
"""
import time
from concurrent.futures import ThreadPoolExecutor, as_completed


def stage(name):
    print("== STAGE:", name, flush=True)
    return time.time()


def stage_end(name, t0):
    print("== STAGE DONE: %s (%.0fs)" % (name, time.time() - t0), flush=True)


def parallel_phase(job, phase_name, func, max_workers, st, save_fn):
    """يشغّل func(i) لكل مشهد لسه ماعندهوش phase_name. بيرجع عدد اللي خلص."""
    total = len(job["scenes"])
    todo = [i for i, sc in enumerate(job["scenes"]) if not sc.get(phase_name)]
    if not todo:
        return 0
    print("== STAGE: %s scene %d/%d (parallel x%d)"
          % (phase_name, todo[0] + 1, total, max_workers), flush=True)
    t0 = time.time()
    done_count = 0
    # آخر سبب فشل لكل مرحلة: من غيره الخطأ الحقيقي (قرص مليان، TTS وقع) بيضيع
    # والباني بيقول "scenes incomplete" بس.
    errors = job.setdefault("phase_errors", {})
    errors.pop(phase_name, None)
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            futures = {ex.submit(func, i): i for i in todo}
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    fut.result()
                    job["scenes"][i][phase_name] = True
                    done_count += 1
                    save_fn(st)
                    print("== STAGE DONE: %s scene %d/%d (%ds)"
                          % (phase_name, i + 1, total, int(time.time() - t0)), flush=True)
                except Exception as e:
                    errors[phase_name] = "scene %d: %s: %s" % (
                        i + 1, type(e).__name__, str(e)[:160])
                    print(("  FAIL %s scene %d: %r" % (phase_name, i + 1, e))[:200], flush=True)
    except Exception as e:
        print(("Parallel phase %s failed: %r" % (phase_name, e))[:150], flush=True)
    return done_count


def _file(work, i, ext, min_size=1):
    import os
    p = os.path.join(work, "%d.%s" % (i, ext))
    return os.path.isfile(p) and os.path.getsize(p) >= min_size


def missing_scenes(job, work):
    """المشاهد الناقصة: صوت + ميديا (صورة أو مقطع).

    المشهد اللي جاله فيديو ستوك مالوش صورة، وكان بيتحسب ناقص "image" رغم إنه
    جاهز - وده كان بيوقف البناء على مشاهد سليمة. الميديا بتتحسب موجودة لو فيه
    صورة صالحة أو مقطع صالح، والقايمة بتقول "N:image" للوسيط الناقص.

    تحذير: "فيه مقطع" هنا معناه "الميديا موجودة"، والفحص ده سليم بس لأن بناء
    المقطع الحقيقي محتاج صورة المشهد. أي مسار جديد بيطلّع مقطع من غير صورة
    (زي كليب من مشهد تاني) لازم يتحقق من الصورة بنفسه، وإلا الفحص هيعدّي
    مشهد من غير صورة.
    """
    missing = []
    for i, sc in enumerate(job.get("scenes", [])):
        if not (sc.get("audio") and _file(work, i, "mp3")):
            missing.append("%d:audio" % (i + 1))
        has_image = bool(sc.get("image")) and _file(work, i, "jpg")
        has_clip = bool(sc.get("clip")) and _file(work, i, "mp4", 10000)
        if not (has_image or has_clip):
            missing.append("%d:image" % (i + 1))
        elif not has_clip:
            # صورة من غير مقطع: الميديا موجودة بس الدمج محتاج المقطع
            missing.append("%d:clip" % (i + 1))
    return missing


def all_scenes_ready(job, work):
    return not missing_scenes(job, work)
