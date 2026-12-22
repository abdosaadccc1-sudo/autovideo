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
                    print(("  FAIL %s scene %d: %r" % (phase_name, i + 1, e))[:200], flush=True)
    except Exception as e:
        print(("Parallel phase %s failed: %r" % (phase_name, e))[:150], flush=True)
    return done_count


def missing_scenes(job, work):
    """المشاهد الناقصة على القرص (صورة/صوت/مقطع). قايمة زي "3:clip"."""
    import os
    missing = []
    for i, sc in enumerate(job.get("scenes", [])):
        for ext, key in (("jpg", "image"), ("mp3", "audio"), ("mp4", "clip")):
            if not sc.get(key) or not os.path.isfile(os.path.join(work, "%d.%s" % (i, ext))):
                missing.append("%d:%s" % (i + 1, key))
    return missing


def all_scenes_ready(job, work):
    return not missing_scenes(job, work)
