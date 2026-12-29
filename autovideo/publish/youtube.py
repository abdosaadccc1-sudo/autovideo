"""رفع يوتيوب: جلسة resumable، ومعرّف الفيديو، والحصة.

QuotaStop معناها "استنى لبكرة"، PermanentError معناها "متعاودش"، وأي
استثناء تاني معناه "مش عارفين" فالعلم بيفضل مرفوع.
"""
import os
import time

import requests

from autovideo import config
from autovideo.errors import QuotaStop
from autovideo.notify import notify_upload_failure
from autovideo.publish import playlists
from autovideo.publish.base import (clear_uncertain, is_final_client_error,
                                    mark_uncertain)
from autovideo.publish.desc import build_desc
from autovideo.upload_log import log_upload_error


def yt_headers(cfg=None, waits=(5, 15, 30, 60)):
    """هيدر يوتيوب بتوكن جديد. أخطاء الشبكة بتتعاد عليها قبل ما ترمي."""
    cfg = config.CFG if cfg is None else cfg
    last = None
    for i in range(len(waits) + 1):
        try:
            tok = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": cfg["yt_client_id"], "client_secret": cfg["yt_client_secret"],
                "refresh_token": cfg["yt_refresh_token"],
                "grant_type": "refresh_token"}, timeout=60)
            tok.raise_for_status()
            return {"Authorization": "Bearer " + tok.json()["access_token"]}
        except (requests.ConnectionError, requests.Timeout) as e:
            last = e
            if i < len(waits):
                print("YouTube token network error, retry %d in %ds" % (i + 1, waits[i]))
                time.sleep(waits[i])
    raise last


def find_uploaded(headers, title):
    """آخر فيديو على القناة بنفس العنوان، لو الرد ضاع بعد الرفع."""
    try:
        c = requests.get("https://www.googleapis.com/youtube/v3/channels",
                         params={"part": "contentDetails", "mine": "true"},
                         headers=headers, timeout=30).json()
        pl = c["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        it = requests.get("https://www.googleapis.com/youtube/v3/playlistItems",
                          params={"part": "snippet", "playlistId": pl, "maxResults": 5},
                          headers=headers, timeout=30).json()
        for x in it.get("items", []):
            if x["snippet"]["title"] == title[:100]:
                return x["snippet"]["resourceId"]["videoId"]
    except Exception:
        pass
    return None


THUMB_ATTEMPTS = 2          # محاولتين: واحدة فورية، وتانية بعد THUMB_RETRY_WAIT
THUMB_RETRY_WAIT = 5        # ثواني بين المحاولتين
THUMB_FINAL = (400, 401, 403, 404)   # صلاحية أو طلب غلط: إعادة المحاولة مش بتنفع


def set_thumbnail(job, video_id, make_thumb_fn, headers_fn=None, cfg=None, http=None):
    """يرفع صورة الغلاف لفيديو على يوتيوب. بيرجع True/False.

    توليد الصورة نفسه بييجي من برّه (make_thumb_fn) عشان ده ملف رفع بس.

    ليه محاولتين وتنبيه: الغلاف هو الفرق بين فيديو بيتشاف وفيديو بيعدي،
    وفشله مكانش بيطلع في أي مكان — سطر في اللوج بس، والفيديو بينشر بفريم
    عشوائي. دلوقتي بنعيد مرة واحدة على الأخطاء المؤقتة (٥xx/429/شبكة)،
    وبنبعت تنبيه فيه معرّف الفيديو لو فشل في الآخر، عشان يتصلح في التشغيل
    اللي بعده. النشر نفسه مابيتوقفش: الغلاف الناقص أخف من موعد ضايع.
    """
    http = http or requests
    cfg = config.CFG if cfg is None else cfg
    headers_fn = headers_fn or (lambda: yt_headers(cfg))
    title = str(job.get("title") or "")
    vid = str(video_id or "")
    try:
        thumb_path = make_thumb_fn(job)
    except Exception as e:
        print("Thumbnail generation failed:", repr(e)[:100])
        notify_upload_failure("YouTube thumbnail", title,
                              "video %s: generation failed: %s" % (vid, repr(e)[:120]))
        return False
    if not thumb_path or not os.path.isfile(thumb_path) or os.path.getsize(thumb_path) == 0:
        print("Thumbnail skipped: image file missing or empty")
        notify_upload_failure("YouTube thumbnail", title,
                              "video %s: image file missing or empty" % vid)
        return False
    last = ""
    for attempt in range(THUMB_ATTEMPTS):
        try:
            h = headers_fn()
            with open(thumb_path, "rb") as f:
                tr = http.post(
                    "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                    params={"videoId": vid, "uploadType": "media"},
                    headers={**h, "Content-Type": "image/jpeg"},
                    data=f.read(), timeout=120)
            if 200 <= tr.status_code < 300:
                print("Thumbnail uploaded:", tr.status_code)
                return True
            last = "HTTP %s %s" % (tr.status_code, getattr(tr, "text", "")[:100])
            print("Thumbnail upload failed:", last)
            if tr.status_code in THUMB_FINAL:
                break
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, str(e)[:120])
            print("Thumbnail upload error:", last)
        if attempt < THUMB_ATTEMPTS - 1:
            time.sleep(THUMB_RETRY_WAIT)
    notify_upload_failure("YouTube thumbnail", title,
                          "video %s: %s" % (vid, last or "failed"))
    return False


def upload_youtube(job, path, st=None, save_callback=None, build_desc_fn=None,
                   privacy=None, headers_fn=None, find_fn=None, cfg=None):
    """رفع فيديو على يوتيوب. بيرجع المعرّف، أو None لو مش عارفينه.

    privacy=None يعني اقرأها من config.json زي العادة. تمرير قيمة صريحة
    بيستخدمه مسار الأذكار، اللي بينشر public مهما كان إعداد الفيديوهات الطويلة.
    """
    cfg = config.CFG if cfg is None else cfg
    build_desc_fn = build_desc_fn or build_desc
    headers_fn = headers_fn or (lambda: yt_headers(cfg))
    find_fn = find_fn or find_uploaded
    h = headers_fn()
    # الافتراضي unlisted جوه الكود نفسه: تشغيل من غير input ماينفعش ينشر public
    privacy = str(privacy if privacy is not None
                  else cfg.get("privacy", "unlisted")).lower()
    if privacy not in ("public", "private", "unlisted"):
        print("privacy=%r غير معروف؛ بنستخدم unlisted" % privacy, flush=True)
        privacy = "unlisted"
    meta = {"snippet": {"title": job["title"][:100],
                        "description": build_desc_fn(job, "yt"),
                        "tags": job.get("tags", [])[:15],
                        "defaultLanguage": "ar", "defaultAudioLanguage": "ar",
                        "categoryId": "27"},
            "status": {"privacyStatus": privacy,
                       "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True}}
    size = os.path.getsize(path)
    mark_uncertain(job, "yt_upload_uncertain", st, save_callback)
    try:
        init = requests.post(
            "https://www.googleapis.com/upload/youtube/v3/videos",
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={**h, "X-Upload-Content-Type": "video/mp4",
                     "X-Upload-Content-Length": str(size)},
            json=meta, timeout=60)
        if init.status_code in (403, 429):
            clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            raise QuotaStop("YouTube quota")
        init.raise_for_status()
        location = init.headers.get("Location")
        if not location:
            return None
        with open(path, "rb") as f:
            r = requests.put(location, data=f,
                             headers={"Content-Type": "video/mp4"}, timeout=3600)
        if r.status_code in (403, 429):
            clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            raise QuotaStop("YouTube quota")
        r.raise_for_status()
        try:
            vid = r.json().get("id")
        except Exception:
            vid = find_fn(h, job["title"])
        if not vid:
            print("WARNING: upload finished but id unknown; verify YouTube Studio")
            return None
        job["video_id"] = vid
        clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
        print("Uploaded:", vid)
        # القائمة بعد الرفع، وbest-effort: الرفع نجح خلاص وفشل القائمة مش سببه
        # إعادة رفع. الدالة نفسها مابترميش، والـtry ده حزام تاني بس.
        try:
            playlists.file_video(job, vid, headers=h, cfg=cfg)
        except Exception as e:
            print("playlist filing skipped:", repr(e)[:120])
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
        log_upload_error("youtube", job, code, reason, body)
        if code == 403 and reason == "quotaExceeded":
            clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
            notify_upload_failure("YouTube", job.get("title", ""), "quotaExceeded")
            raise QuotaStop("YouTube quota: " + reason)
        notify_upload_failure("YouTube", job.get("title", ""),
                              (reason or "") + " HTTP " + str(code))
        if is_final_client_error(code):
            clear_uncertain(job, "yt_upload_uncertain", st, save_callback)
        raise
    except requests.RequestException as e:
        log_upload_error("youtube", job, None, type(e).__name__, str(e)[:300])
        raise
