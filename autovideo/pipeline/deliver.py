"""خطوة رفع إنستجرام الواحدة، وعدّاد محاولاتها.

التخطي (فيديو أطول من حد إنستجرام) مش فشل: مفيش عدّاد محاولات، مفيش
إشعار فشل، وإنستجرام بيتشال من متطلبات المهمة دي عشان تخلص عادي بدل ما
تفضل معلقة للأبد.
"""
from autovideo import config
from autovideo.notify import notify
from autovideo.upload_log import log_upload_error
from autovideo.publish.desc import ig_caption
from autovideo.publish.instagram import InstagramSkipped, upload_instagram
from autovideo.state import save as save_state


def ig_deliver(job, required, final, st, cfg=None, save=None, notify_fn=None,
               upload_fn=None, caption_fn=None):
    """بيرجع "ok" أو "skipped" أو "failed"."""
    cfg = config.CFG if cfg is None else cfg
    save = save or save_state
    notify_fn = notify_fn or notify
    upload_fn = upload_fn or upload_instagram
    caption_fn = caption_fn or ig_caption
    try:
        if not str(job.get("ig_caption") or "").strip():
            job["ig_caption"] = caption_fn(job)
        upload_fn(job, final, st, cfg, save_callback=save)
        return "ok"
    except InstagramSkipped as _skip:
        print(str(_skip))
        required["ig"] = False
        job["required_uploads"] = required
        job["ig_skipped"] = "duration"
        return "skipped"
    except Exception as _ie:
        job["ig_attempts"] = int(job.get("ig_attempts") or 0) + 1
        job["ig_last_error"] = repr(_ie)[:300]
        _igmax = int(cfg.get("ig_max_attempts", 3))
        # الفشل بيتسجل في upload_errors.jsonl مع الحالة، عشان يفضل في الريبو
        # ويطلع في publish_gaps بسبب حقيقي بدل "مفيش معرّف".
        try:
            log_upload_error("instagram", job, None, type(_ie).__name__,
                             str(_ie)[:300])
        except Exception:
            pass
        print("Instagram upload failed (attempt %s/%s): %s"
              % (job["ig_attempts"], _igmax, repr(_ie)[:200]))
        try:
            notify_fn("⚠️ فشل رفع إنستجرام (محاولة %s/%s): %s"
                      % (job["ig_attempts"], _igmax, repr(_ie)[:120]))
        except Exception:
            pass
        if job["ig_attempts"] >= _igmax:
            # مابنشيلهاش من required: منصة فشلت مش منصة مش مطلوبة. شيلها كان
            # بيخلي التشغيل يخلص أخضر وهي ناقصة، ومحدش يعرف (فشل صامت).
            # دلوقتي platform_complete بتفشل وpublish_gaps بتسميها بسببها.
            print("Instagram failed %s times - it stays required, so the job "
                  "will end INCOMPLETE and publish_gaps will name it"
                  % job["ig_attempts"])
        return "failed"
    finally:
        save(st)
