import os
import requests
from auto_video_candidate import CFG, QuotaStop, _yt_headers, _find_uploaded, build_desc
from av.upload_base import mark_uncertain as _mark_uncertain, clear_uncertain as _clear_uncertain

def upload_youtube(job, path, st=None, save_callback=None, build_desc_fn=None,
                   privacy=None):
    """رفع فيديو على يوتيوب. بيرفع QuotaStop لو الحصة خلصت، PermanentError لو رفض نهائي.

    privacy=None يعني اقرأها من config.json زي العادة. تمرير قيمة صريحة
    بيستخدمه مسار الأذكار، اللي بينشر public مهما كان إعداد الفيديوهات الطويلة.
    """
    if build_desc_fn is None:
        build_desc_fn = build_desc
    h = _yt_headers()
    privacy = str(privacy if privacy is not None else CFG.get("privacy", "public")).lower()
    if privacy not in ("public", "private", "unlisted"):
        privacy = "public"
    meta = {"snippet": {"title": job["title"][:100],
                        "description": build_desc_fn(job, "yt"),
                        "tags": job.get("tags", [])[:15],
                        "defaultLanguage": "ar", "defaultAudioLanguage": "ar",
                        "categoryId": "27"},
            "status": {"privacyStatus": privacy,
                       "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True}}
    size = os.path.getsize(path)
    _mark_uncertain(job, "yt_upload_uncertain", st, save_callback)
    try:
        init = requests.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={**h, "X-Upload-Content-Type": "video/mp4",
                     "X-Upload-Content-Length": str(size)},
            json=meta, timeout=60)
        if init.status_code in (403, 429):
            _clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            raise QuotaStop("YouTube quota")
        init.raise_for_status()
        location = init.headers.get("Location")
        if not location:
            return None
        with open(path, "rb") as f:
            r = requests.put(location, data=f,
                             headers={"Content-Type": "video/mp4"}, timeout=3600)
        if r.status_code in (403, 429):
            _clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            raise QuotaStop("YouTube quota")
        r.raise_for_status()
        try:
            vid = r.json().get("id")
        except Exception:
            vid = _find_uploaded(h, job["title"])
        if not vid:
            print("WARNING: upload finished but id unknown; verify YouTube Studio")
            return None
        job["video_id"] = vid
        _clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
        print("Uploaded:", vid)
        return vid
    except QuotaStop:
        raise
    except requests.HTTPError as e:
        response = getattr(e, "response", None)
        code = getattr(response, "status_code", None)
        reason, body = "", ""
        try:
            data = response.json()
            err = data.get("error") or {}
            reason = err.get("status") or ""
            errors = err.get("errors") or []
            if errors:
                reason = errors[0].get("reason") or reason
                body = errors[0].get("message") or ""
        except Exception:
            body = (response.text if response is not None else "")[:500]
        try:
            from core.upload_log import log_upload_error
            log_upload_error("youtube", job, code, reason, body)
        except Exception:
            pass
        if code == 403 and reason == "quotaExceeded":
            _clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            try:
                from core.notify import notify_upload_failure
                notify_upload_failure("YouTube", job.get("title", ""), "quotaExceeded")
            except Exception:
                pass
            raise QuotaStop("YouTube quota: " + reason)
        try:
            from core.notify import notify_upload_failure
            notify_upload_failure("YouTube", job.get("title", ""),
                                   (reason or "") + " HTTP " + str(code))
        except Exception:
            pass
        if code is not None and 400 <= code < 500 and code not in (408, 425, 429):
            _clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
        raise
    except requests.RequestException as e:
        try:
            from core.upload_log import log_upload_error
            log_upload_error("youtube", job, None, type(e).__name__, str(e)[:300])
        except Exception:
            pass
        raise
