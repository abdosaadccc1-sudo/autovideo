"""نشر فيديوهات الأذكار على يوتيوب وفيسبوك.

نفس قاعدة الفيديوهات الطويلة: مفيش state هنا. فيديو الأذكار بيتنشر مرة واحدة
ومش بيتابع بعدها، فبنمرر st=None عشان ما نلمسش state.json بتاع الفيديوهات
الطويلة.
"""
import os
import requests

from autovideo import upload_log
from autovideo.publish import facebook, instagram, youtube

# الأذكار بتنشر عام دايمًا، مهما كان إعداد privacy في config.json.
PRIVACY = "public"
TAGS = ["أذكار", "إسلام", "shorts"]

# الفيديوهات الطويلة بترفع على v27.0. مسار الستوري لسه على v20.0 زي القديم
# بالظبط، لحد ما يتقرر توحيده.
FB_STORY_VERSION = "v20.0"


def _job(title, desc):
    return {"title": str(title or "")[:100],
            "description": str(desc or ""),
            "tags": list(TAGS),
            "hashtags": [],
            "chapters": [],
            "sources": []}


def fixed_desc(desc):
    """الوصف اللي بيتنشر هو النص اللي جاي بالحرف، من غير أي إضافات."""
    text = str(desc or "")
    return lambda job, plat=None: text


def publish_youtube(path, title, desc, log=print, cfg=None):
    """بيرجع id الفيديو أو None. الفشل بيتكتب في اللوج ومش بيرمي استثناء."""
    job = _job(title, desc)
    try:
        vid = youtube.upload_youtube(job, path, st=None, save_callback=None,
                                     build_desc_fn=fixed_desc(desc),
                                     privacy=PRIVACY, cfg=cfg)
    except Exception as e:
        log("❌ يوتيوب فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
        # الفشل الصامت: اللوج لوحده بيضيع، والسجل كان بيتكتب بمعرّفات فاضية.
        # كل مسار بيرجع من غير id لازم يسيب صف في upload_errors.jsonl.
        upload_log.log_upload_error("youtube", job, None,
                                    "exception: %s" % type(e).__name__,
                                    str(e)[:600])
        return None
    if not vid:
        log("❌ يوتيوب: الرفع ما رجعش id — راجع يوتيوب ستوديو قبل أي إعادة")
        upload_log.log_upload_error("youtube", job, None, "no_video_id",
                                    "upload_youtube رجع من غير id")
        return None
    log("✅ يوتيوب: %s" % vid)
    return vid


def publish_facebook(path, title, desc, log=print, cfg=None):
    """بيرجع id الفيديو، أو "skipped" لو فيسبوك مقفول بالإعداد، أو None لو فشل."""
    if not facebook.enabled_for("adhkar"):
        log(facebook.route_skip_line("adhkar"))
        return "skipped"
    job = _job(title, desc)
    try:
        vid = facebook.upload_facebook(job, path, st=None, save_callback=None,
                                       build_desc_fn=fixed_desc(desc),
                                       attach_thumb=False, cfg=cfg, route="adhkar")
    except Exception as e:
        log("❌ فيسبوك فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
        upload_log.log_upload_error("facebook", job, None,
                                    "exception: %s" % type(e).__name__,
                                    str(e)[:600])
        return None
    if not vid:
        log("❌ فيسبوك: الرفع ما رجعش id — راجع الصفحة قبل أي إعادة")
        upload_log.log_upload_error("facebook", job, None, "no_video_id",
                                    "upload_facebook رجع من غير id")
        return None
    log("✅ فيسبوك: %s" % vid)
    return vid


def upload_facebook_story(video_path, cfg, http=requests, log=print, result=None):
    """ستوري فيسبوك (3 مراحل: start، رفع الملف، finish). بيرجع True/False.

    لا نرسل finish إلا بعد تأكيد نجاح رفع الملف نفسه؛ رد start وحده لا يعني
    أن الفيديو وصل إلى Meta. ده يمنع خطأ Video Upload Is Missing ويترك
    فشل الستوري منفصلًا عن نجاح الفيديو/البوست الأساسي.

    `result` (اختياري): dict بيتعبّى بـ{ok, stage, reason, skipped} عشان
    النتيجة تتسجل في history.json بدل ما تضيع في اللوج بس.
    """
    def note(ok, stage, reason="", skipped=False):
        if result is not None:
            result.update({"ok": bool(ok), "stage": stage,
                           "reason": str(reason)[:300], "skipped": bool(skipped)})
        return ok
    if not facebook.enabled_for("adhkar"):
        line = facebook.route_skip_line("adhkar")
        log(line)
        return note(False, "skipped", line, skipped=True)
    page_token = cfg.get("fb_page_token")
    page_id = cfg.get("fb_page_id")
    if not page_token or not page_id:
        line = "مفيش fb_page_id / fb_page_token في config.json"
        log("⏭ فيسبوك ستوري: " + line)
        return note(False, "skipped", line, skipped=True)
    url = "https://graph.facebook.com/%s/%s/video_stories" % (FB_STORY_VERSION, page_id)
    r = http.post(url, data={"access_token": page_token, "upload_phase": "start"})
    if r.status_code != 200:
        log("FB Story start failed: %s" % r.text)
        return note(False, "start", "HTTP %s %s" % (r.status_code, str(getattr(r, "text", ""))[:200]))
    data = r.json()
    video_id, upload_url = data.get("video_id"), data.get("upload_url")
    if not video_id or not upload_url:
        line = "رد start ناقص video_id/upload_url"
        log("FB Story start response missing video_id or upload_url")
        return note(False, "start", line)
    # rupload.facebook.com بيقرا بايتس الفيديو خام مع هيدرين أرقام: offset
    # وfile_size. الـmultipart اللي كان هنا بيوصّل هيدر Offset فاضي، وMeta
    # بترمي ParameterValidationError: "Header Offset not convertable to
    # unsigned long" (٣٠ ديسمبر). الصح: octet-stream + offset 0.
    try:
        size = os.path.getsize(video_path)
        with open(video_path, "rb") as f:
            uploaded = http.post(
                upload_url,
                headers={
                    "Authorization": "OAuth %s" % page_token,
                    "offset": "0",
                    "file_size": str(size),
                    "Content-Type": "application/octet-stream",
                },
                data=f,
                timeout=600)
    except Exception as e:
        log("FB Story file upload failed (%s): %s" % (type(e).__name__, str(e)[:160]))
        return note(False, "upload", "%s: %s" % (type(e).__name__, str(e)[:160]))
    if not 200 <= uploaded.status_code < 300:
        line = "HTTP %s %s" % (uploaded.status_code, str(getattr(uploaded, "text", ""))[:250])
        log("FB Story file upload failed: " + line)
        return note(False, "upload", line)
    finish = http.post(url, data={"access_token": page_token,
                                  "upload_phase": "finish", "video_id": video_id})
    if finish.status_code == 200:
        log("✅ Facebook Story uploaded!")
        return note(True, "finish")
    line = "HTTP %s %s" % (finish.status_code, str(getattr(finish, "text", ""))[:250])
    log("FB Story finish failed: %s" % finish.text)
    return note(False, "finish", line)


def publish_instagram(video_path, cfg, log=print):
    """ريل + ستوري على إنستجرام. بيرجع (ريل, ستوري)."""
    reel = story = False
    try:
        reel = bool(instagram.upload_instagram_reel({}, video_path, cfg))
        story = bool(instagram.publish_instagram_story({}, video_path, cfg))
    except Exception as e:
        log("❌ إنستجرام فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
    return reel, story
