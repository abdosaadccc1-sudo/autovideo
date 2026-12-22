"""يفك علامات *_uncertain العالقة (سبب توقف المهام بعد قتل Termux أثناء الرفع)."""
import time

FLAGS = {
    "yt": ("yt_upload_uncertain", "video_id"),
    "fb": ("fb_upload_uncertain", "fb_video_id"),
    "tt": ("tiktok_upload_uncertain", "tiktok_done"),
    "ig": ("ig_publish_uncertain", "ig_media_id"),
}


def resolve_uncertain(job, st, save, verifiers=None, max_age=6 * 3600, log=print):
    """- لو المنصة ليها verifier ولقى الفيديو: يسجله كمرفوع ويشيل العلامة.
    - يوتيوب فقط: لو بعد max_age ما لقاش أثر، يشيل العلامة عشان يعيد الرفع.
    - باقي المنصات تفضل محجوبة (تكرار النشر ضرر)؛ بتتطبع رسالة للمراجعة اليدوية."""
    if not job:
        return
    verifiers = verifiers or {}
    seen = job.setdefault("uncertain_since", {})
    changed = False
    for p, (flag, done) in FLAGS.items():
        if not job.get(flag):
            if seen.pop(p, None) is not None:
                changed = True
            continue
        t0 = seen.setdefault(p, time.time())
        changed = True
        vid = None
        if p in verifiers:
            try:
                vid = verifiers[p]()
            except Exception as e:
                log("verify %s failed: %r" % (p, e))
        if vid:
            job[done] = vid
            job.pop(flag, None)
            seen.pop(p, None)
            log("%s: found on platform (%s), marked uploaded" % (p, vid))
        elif p == "yt" and time.time() - t0 > max_age:
            job.pop(flag, None)
            seen.pop(p, None)
            log("yt: uncertain for >%dh with no trace, will retry upload" % (max_age // 3600))
        else:
            log("%s: still uncertain (manual check needed)" % p)
    if changed:
        save(st)
