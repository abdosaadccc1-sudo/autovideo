"""نشر فيديو اتعمل في تشغيل سابق، من غير إعادة رندر.

الفيديو نفسه هو اللي اتراجع سكربته: التشغيل اللي بناه ساب الـartifact،
والسكربت اللي بناه هو اللي عدّى على سلسلة المراجعة. الموديول ده مابيولّدش
ومابيعدّلش أي حاجة - بيقرا الـjob من state.json عند commit معيّن، ويرفع
الفيديو الموجود على يوتيوب.

قواعد الأمان: مفيش رفع لو الحالة مالهاش job، أو الفيديو مش موجود، أو الـjob
بيقول إنه اترفع قبل كده، أو فيه علامة "رفع غير مؤكد" - عشان الفيديو مايتنشرش
مرتين على قناة حقيقية.
"""
import json
import os

from autovideo import config
from autovideo.publish import youtube as youtube_platform
from autovideo.publish.base import uncertain_flags

# أقل من كده مش فيديو، وده غالباً ملف ناقص أو artifact مافيهوش حاجة.
MIN_BYTES = 100 * 1024


class Refused(Exception):
    """الرفع اترفض قبل ما يبدأ: الحالة أو الملف مش مطابقين."""


def load(state_path):
    with open(state_path, encoding="utf-8") as f:
        st = json.load(f)
    if not isinstance(st, dict):
        raise Refused("state.json مش object")
    job = st.get("job") or {}
    if not isinstance(job, dict):
        raise Refused("الـjob في الحالة مش object")
    return st, job


def check(job, path):
    """يرجع حجم الملف، أو يرمي Refused. مابيرفعش حاجة."""
    job = job or {}
    if not job.get("title"):
        raise Refused("مفيش job في الحالة - مفيش عنوان ولا سكربت نعتمد عليه")
    if not os.path.isfile(path):
        raise Refused("ملف الفيديو مش موجود: %s" % path)
    size = os.path.getsize(path)
    if size < MIN_BYTES:
        raise Refused("ملف الفيديو صغير أوي: %d bytes" % size)
    if job.get("video_id"):
        raise Refused("الفيديو ده اترفع قبل كده (video_id=%s)" % job["video_id"])
    flags = uncertain_flags("youtube", job)
    if flags:
        raise Refused("فيه رفع غير مؤكد من قبل (%s) - مش بعيد المحاولة"
                      % ",".join(flags))
    # تصريح المراجعة لازم يكون على الـartifact نفسه. غيابه = مرفوض: مفيش
    # «مفيش مشكلة» افتراضية لمهمة ماتعرفش عنها حاجة.
    if not job.get("review_clear"):
        raise Refused("مفيش تصريح مراجعة على الـartifact (review_clear) - "
                      "شغّل review_only على الحالة دي الأول")
    flagged = int(job.get("review_flagged_unchanged") or 0)
    if flagged:
        raise Refused("%d معلومة التدقيق شالها أو لطّفها لسه في النص (أولها: %s)"
                      % (flagged, str(job.get("review_top_flag") or "")[:60]))
    return size


def publish(state_path, video_path, cfg=None, privacy=None, save=None, log=print):
    """يرفع الفيديو الموجود. بيرجع المعرّف، أو None لو ماعرفناهوش."""
    st, job = load(state_path)
    size = check(job, video_path)
    cfg = config.CFG if cfg is None else cfg
    log("EXISTING: %s (%d bytes) - %s"
        % (video_path, size, str(job.get("title"))[:70]))
    vid = youtube_platform.upload_youtube(
        job, video_path, st=st, save_callback=save, privacy=privacy, cfg=cfg)
    if not vid:
        log("EXISTING: مفيش معرّف رجع - راجع القناة قبل أي إعادة محاولة")
        return None
    job["video_id"] = vid
    job["uploaded"] = True
    if save is not None:
        save(st)
    log("EXISTING: uploaded %s" % vid)
    log("EXISTING: https://youtu.be/%s" % vid)
    return vid


def save_to(state_path):
    """دالة حفظ تكتب نفس ملف الحالة اللي اتقرا منه."""
    def _save(st):
        tmp = state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
        os.replace(tmp, state_path)
    return _save


def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m autovideo.publish.existing <state.json> <video.mp4>")
        return 2
    state_path, video_path = argv
    privacy = os.environ.get("PRIVACY") or None
    try:
        vid = publish(state_path, video_path, privacy=privacy,
                      save=save_to(state_path))
    except Refused as e:
        print("EXISTING: مرفوض - %s" % e, flush=True)
        return 1
    return 0 if vid else 1


if __name__ == "__main__":
    raise SystemExit(main())
