import os
import requests
from auto_video_candidate import CFG, build_desc
from av.upload_base import mark_uncertain as _mark_uncertain, clear_uncertain as _clear_uncertain

def _fb_thumb_path(job):
    """صورة غلاف فيسبوك من السكريبت الرئيسي (من غير import جديد) أو None."""
    try:
        import sys
        for name in ("auto_video_candidate", "__main__"):
            m = sys.modules.get(name)
            fn = getattr(m, "make_thumb_fb", None) if m else None
            if fn:
                p = fn(job)
                if p and os.path.isfile(p) and os.path.getsize(p) > 0:
                    return p
                return None
    except Exception as e:
        print("FB thumb skipped:", repr(e)[:100])
    return None


def upload_facebook(job, video_path, st=None, save_callback=None, build_desc_fn=None,
                    attach_thumb=True):
    """attach_thumb=False بيستخدمه مسار الأذكار: مفيش صورة غلاف لسكريبت تاني."""
    if build_desc_fn is None:
        build_desc_fn = build_desc
    page_id = CFG.get("fb_page_id")
    page_token = CFG.get("fb_page_token")
    if not page_id or not page_token:
        print("تخطي فيسبوك: بيانات الصفحة غير موجودة")
        return None
    url = f"https://graph.facebook.com/v20.0/{page_id}/videos"
    _mark_uncertain(job, "fb_upload_uncertain", st, save_callback)
    try:
        _tp = _fb_thumb_path(job) if attach_thumb else None
        response = None
        for _use_thumb in ((True, False) if _tp else (False,)):
            with open(video_path, "rb") as video_file:
                files = {"source": (os.path.basename(video_path), video_file, "video/mp4")}
                if _use_thumb:
                    with open(_tp, "rb") as _tf:
                        files["thumb"] = ("thumb.jpg", _tf.read(), "image/jpeg")
                data = {"title": str(job.get("title", ""))[:250],
                        "description": build_desc_fn(job, "fb"), "access_token": page_token}
                response = requests.post(url, data=data, files=files, timeout=3600)
            if not (_use_thumb and 400 <= response.status_code < 500
                    and response.status_code not in (408, 425, 429)):
                break
            print("Facebook rejected the thumbnail; retrying without it:", response.status_code)
        if 400 <= response.status_code < 500:
            if response.status_code not in (408, 425, 429):
                _clear_uncertain(job, "fb_upload_uncertain", st, save_callback)
            try:
                from core.notify import notify_upload_failure
                notify_upload_failure("Facebook", job.get("title", ""),
                                       "HTTP %d" % response.status_code)
            except Exception:
                pass
            try:
                from core.upload_log import log_upload_error
                _body = ""
                try:
                    _body = (response.json().get("error") or {}).get("message") or response.text[:400]
                except Exception:
                    _body = response.text[:400]
                log_upload_error("facebook", job, response.status_code, "4xx", _body)
            except Exception:
                pass
            print("Facebook rejection/uncertain response:", response.status_code)
            return None
        if response.status_code >= 500:
            try:
                from core.upload_log import log_upload_error
                log_upload_error("facebook", job, response.status_code, "5xx", response.text[:400])
            except Exception:
                pass
            print("Facebook server error:", response.status_code)
            return None
        video_id = response.json().get("id")
        if not video_id:
            try:
                from core.upload_log import log_upload_error
                log_upload_error("facebook", job, response.status_code, "no_video_id", response.text[:400])
            except Exception:
                pass
            print("Facebook response missing video ID")
            return None
        job["fb_video_id"] = video_id
        _clear_uncertain(job, "fb_upload_uncertain", st, save_callback)
        print("Facebook uploaded:", video_id)
        return video_id
    except Exception as e:
        try:
            from core.upload_log import log_upload_error
            _code = getattr(getattr(e, "response", None), "status_code", None)
            _body = ""
            try:
                _body = (e.response.json().get("error") or {}).get("message") or ""
            except Exception:
                pass
            log_upload_error("facebook", job, _code, type(e).__name__, _body or repr(e)[:300])
        except Exception:
            pass
        print("Facebook upload uncertain:", repr(e)[:150])
        return None


def upload_facebook_photo(job, image_path, st=None, save_callback=None):
    """يرفع صورة على فيسبوك كبوست."""
    page_id = CFG.get("fb_page_id")
    page_token = CFG.get("fb_page_token")
    if not page_id or not page_token:
        print("تخطي صورة فيسبوك: بيانات الصفحة غير موجودة")
        return None
    
    url = f"https://graph.facebook.com/v20.0/{page_id}/photos"
    try:
        with open(image_path, "rb") as f:
            files = {"source": (os.path.basename(image_path), f, "image/jpeg")}
            data = {
                "message": job.get("quote_text", "حكمة اليوم"),
                "access_token": page_token
            }
            r = requests.post(url, data=data, files=files, timeout=120)
        if r.ok:
            print("✅ Facebook quote photo uploaded:", r.json().get("id"))
            return r.json().get("id")
        else:
            try:
                from core.upload_log import log_upload_error
                log_upload_error("facebook_photo", job, r.status_code, "photo_failed", r.text[:400])
            except Exception:
                pass
            print("❌ Facebook photo upload failed:", r.status_code, r.text[:150])
    except Exception as e:
        try:
            from core.upload_log import log_upload_error
            log_upload_error("facebook_photo", job, None, type(e).__name__, repr(e)[:300])
        except Exception:
            pass
        print("❌ Facebook photo upload error:", repr(e)[:100])
    return None
