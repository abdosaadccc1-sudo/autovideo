"""يطابق state.json مع الملفات الفعلية قبل أي مرحلة.
الاستخدام في main() بعد st = load():  reconcile(job, WORK, final_path)

الفحص هنا متسامح عن قصد: بيكشف الملفات الناقصة والتالفة بس، ومش بيحكم على
جودة الصورة أو الكليب. أي فحص متشدد هنا معناه إعادة توليد مشاهد سليمة
(فلوس ووقت على الفاضي).
"""
import os

from shots import _dur

MIN_CLIP_BYTES = 10000
MIN_IMAGE_BYTES = 1000


def _good_image(path):
    """صورة موجودة وممكن تفتح. من غير أي حكم على المحتوى."""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < MIN_IMAGE_BYTES:
            return False
        from PIL import Image
        with Image.open(path) as im:
            im.load()
            return im.width >= 320 and im.height >= 180
    except Exception:
        return False


def valid_clip(path, want_dur=None):
    """كليب موجود، مش صغير، وطوله قريب من المطلوب.

    لو مقدرناش نقيس المدة بنرجّع True: أحسن نسيب ملف مش متأكدين منه
    بدل ما نمسحه ونعيد التوليد.
    """
    try:
        if not os.path.isfile(path) or os.path.getsize(path) < MIN_CLIP_BYTES:
            return False
        d = _dur(path)
        if d <= 0:
            return True
        if want_dur and d < float(want_dur) * 0.5:
            return False
        return True
    except Exception:
        return False


def _audio_ok(p):
    try:
        return os.path.isfile(p) and os.path.getsize(p) > 1000 and _dur(p) > 0.5
    except Exception:
        return False


def reconcile(job, work, final_path=None, log=print):
    if not job:
        return 0
    fixed = 0
    for i, sc in enumerate(job.get("scenes", [])):
        img_ok = _good_image("%s/%d.jpg" % (work, i))
        aud_ok = _audio_ok("%s/%d.mp3" % (work, i))
        clip_ok = False
        if aud_ok and img_ok:
            clip_ok = valid_clip("%s/%d.mp4" % (work, i), _dur("%s/%d.mp3" % (work, i)) + 0.4)

        # لو الصوت أو الصورة ناقصين، الكليب القديم يتمسح عشان ما يتدمجش
        if sc.get("clip") and not clip_ok or (not clip_ok and os.path.exists("%s/%d.mp4" % (work, i))):
            try:
                os.remove("%s/%d.mp4" % (work, i))
            except OSError:
                pass
        for key, ok in (("image", img_ok), ("audio", aud_ok), ("clip", clip_ok)):
            if bool(sc.get(key)) != ok:
                log("state fix: scene %d %s %s -> %s" % (i + 1, key, sc.get(key), ok))
                sc[key] = ok
                fixed += 1
        # لو الصوت اتعاد، الكليب لازم يتعاد
        if not aud_ok:
            sc["clip"] = False

    if job.get("final"):
        if not final_path or not valid_clip(final_path):
            log("state fix: final=True but final video missing/invalid -> False")
            job["final"] = False
            fixed += 1
    if job.get("uploaded") and not (job.get("video_id") or job.get("fb_video_id")
                                    or job.get("tiktok_done")):
        log("state fix: uploaded=True but no platform id -> False")
        job["uploaded"] = False
        fixed += 1
    return fixed
