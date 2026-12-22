"""Safe Instagram Reels delivery via temporary Google Drive hosting.
No automatic retry is performed after an ambiguous publish request.
"""
import json
import os
import time
from urllib.parse import quote

import requests

from av.errors import PermanentError

DRIVE_API = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
OAUTH_URL = "https://oauth2.googleapis.com/token"
DEFAULT_GRAPH_VERSION = "v27.0"

# أقصى طول فيديو بنبعته لإنستجرام. الحسابات المقيّدة بترفض الأطول من كده.
# لو الحد اتغير عند إنستجرام، ده الرقم الوحيد اللي يتعدل.
IG_MAX_SECONDS = 60

class InstagramUploadError(Exception):
    """A safe, non-retryable workflow error; inspect persisted job state."""

class InstagramUncertainError(InstagramUploadError):
    """A remote operation may have succeeded; never repeat it automatically."""

class InstagramSkipped(PermanentError):
    """الفيديو أطول من IG_MAX_SECONDS، فاتخطى من غير أي محاولة رفع.

    مش خطأ: مفيش إعادة محاولة، ومفيش عدّاد فشل، ومفيش إشعار فشل.
    """


def _persist(job, state, save_callback):
    state["job"] = job
    (save_callback or (lambda s: None))(state)


def _refresh_drive_token(cfg, http=requests):
    token = cfg.get("drive_refresh_token")
    client_id = cfg.get("yt_client_id")
    client_secret = cfg.get("yt_client_secret")
    if not all(isinstance(x, str) and x for x in (token, client_id, client_secret)):
        raise InstagramUploadError("Google Drive OAuth settings are incomplete")
    try:
        r = http.post(OAUTH_URL, data={
            "refresh_token": token, "client_id": client_id,
            "client_secret": client_secret, "grant_type": "refresh_token"
        }, timeout=(15, 45))
    except requests.RequestException as e:
        raise InstagramUploadError("Drive token refresh request failed") from e
    if r.status_code != 200:
        raise InstagramUploadError("Drive token refresh rejected (HTTP %s)" % r.status_code)
    try:
        access = r.json().get("access_token")
    except Exception:
        access = None
    if not access:
        raise InstagramUploadError("Drive token refresh returned no access token")
    return access


def _drive_delete(file_id, cfg, http=requests):
    access = _refresh_drive_token(cfg, http)
    try:
        r = http.delete(DRIVE_API + "/files/" + quote(str(file_id), safe=""),
                        headers={"Authorization": "Bearer " + access}, timeout=(15, 45))
    except requests.RequestException:
        return False
    return r.status_code in (200, 204, 404)


def cleanup_pending(job, state, cfg, save_callback=None, http=requests):
    """Retry cleanup only; this function never publishes to Instagram."""
    file_id = job.get("drive_file_id")
    if not job.get("drive_cleanup_pending"):
        return True
    if not file_id:
        job["drive_cleanup_pending"] = False
        _persist(job, state, save_callback)
        return True
    try:
        ok = _drive_delete(file_id, cfg, http)
    except InstagramUploadError:
        ok = False
    if ok:
        job["drive_cleanup_pending"] = False
        job.pop("drive_file_id", None)
    _persist(job, state, save_callback)
    return bool(ok)


def _cleanup_or_mark(job, state, cfg, save_callback, http):
    file_id = job.get("drive_file_id")
    if not file_id:
        return
    try:
        ok = _drive_delete(file_id, cfg, http)
    except InstagramUploadError:
        ok = False
    if ok:
        job.pop("drive_file_id", None)
        job["drive_cleanup_pending"] = False
    else:
        job["drive_cleanup_pending"] = True
    _persist(job, state, save_callback)


def build_caption(job):
    existing = job.get("ig_caption")
    if isinstance(existing, str) and existing.strip():
        return existing.strip()[:2200]
    title = str(job.get("title") or job.get("topic") or "").strip()
    desc = str(job.get("description") or "").strip()
    tags = job.get("hashtags") or []
    if isinstance(tags, str):
        tags = [tags]
    tags_text = " ".join(str(x).strip() for x in tags if str(x).strip())
    parts = [x for x in (title, desc, tags_text) if x]
    caption = "\n\n".join(parts).strip()[:2200]
    job["ig_caption"] = caption
    return caption


def _ig_probe(path, sel, keys):
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries", "stream=" + keys,
                        "-of", "default=nw=1", path], capture_output=True, text=True, timeout=60)
    d = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def _ig_duration(path):
    """طول الفيديو بالثواني، أو None لو مقدرناش نقيسه."""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", path],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return None


def _ig_fix(path):
    """يجهّز نسخة مناسبة لريلز إنستجرام: عمودي 9:16 (خلفية مموّهة للفيديو الأفقي)،
    H.264 yuv420p، صوت AAC 48k. لو فشل التحويل بيرجع الملف الأصلي."""
    import subprocess
    try:
        v = _ig_probe(path, "v:0", "width,height,pix_fmt")
        a = _ig_probe(path, "a:0", "sample_rate")
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        landscape = w > h > 0
        fmt_ok = v.get("pix_fmt") == "yuv420p" and a.get("sample_rate") == "48000"
        if not landscape and fmt_ok and os.path.getsize(path) < 8 * 1048576:
            return path
        if landscape:
            vf = ("split[a][b];"
                  "[a]scale=180:320:force_original_aspect_ratio=increase,crop=180:320,boxblur=6:2,scale=720:1280[bg];"
                  "[b]scale=720:-2[fg];"
                  "[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p")
        else:
            vf = "scale='min(720,iw)':-2,format=yuv420p"
        out = path + ".ig.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-crf", "24",
                        "-maxrate", "3500k", "-bufsize", "7000k", "-r", "30",
                        "-c:a", "aac", "-ar", "48000", "-b:a", "96k", "-ac", "2",
                        "-use_editlist", "0", "-movflags", "+faststart", out], check=True, timeout=3000)
        return out if os.path.getsize(out) > 10000 else path
    except Exception:
        return path


def upload_instagram(job, final_path, state, cfg, save_callback=None, http=requests, sleep_fn=time.sleep, poll_interval=None, poll_timeout=None):
    if job.get("ig_media_id"): return job["ig_media_id"]
    if job.get("ig_publish_uncertain"): raise InstagramUncertainError("Instagram delivery is marked uncertain; manual reconciliation required")
    job["ig_upload_uncertain"] = False  # قبل النشر مفيش خطر تكرار، فنصفّي العلامة القديمة
    if job.get("drive_cleanup_pending"):
        if not cleanup_pending(job, state, cfg, save_callback, http): raise InstagramUploadError("Previous Drive cleanup is still pending")
    if not os.path.isfile(final_path): raise InstagramUploadError("Final video file is missing")
    
    ig_user_id = cfg.get("ig_user_id")
    # config.json بيستخدم fb_page_token. الاسم القديم page_token لسه مقبول.
    ig_token = cfg.get("fb_page_token") or cfg.get("page_token")
    if not ig_user_id or not ig_token: raise InstagramUploadError("Instagram account settings are incomplete")

    # فيديو أطول من الحد: بنتخطاه قبل أي طلب. لو مقدرناش نقيس الطول بنكمّل عادي.
    _dur = _ig_duration(final_path)
    if _dur is not None and _dur > IG_MAX_SECONDS:
        raise InstagramSkipped(
            "Instagram skipped: %s is %.1fs, over the %ds limit"
            % (os.path.basename(final_path), _dur, IG_MAX_SECONDS))

    caption = build_caption(job)
    _persist(job, state, save_callback)
    
    job["ig_upload_uncertain"] = True
    _persist(job, state, save_callback)
    
    version = str(cfg.get("ig_api_version") or DEFAULT_GRAPH_VERSION).strip()
    if not version.startswith("v"): version = "v" + version
    graph = "https://graph.facebook.com/" + version
    
    try:
        r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media", data={"media_type": "REELS", "thumb_offset": "1500", "share_to_feed": "true", "upload_type": "resumable", "caption": caption, "access_token": ig_token}, timeout=(20, 60))
    except requests.RequestException as e: 
        raise InstagramUncertainError("Instagram container creation request failed") from e
        
    if r.status_code not in (200, 201):
        job["ig_upload_uncertain"] = False
        _persist(job, state, save_callback)
        try: 
            err = r.json().get("error", {})
            detail = "Meta: %s (code=%s)" % (err.get("message", ""), err.get("code", ""))
        except Exception: 
            detail = "Meta response: %s" % str(getattr(r, "text", ""))[:500]
        raise InstagramUploadError("Instagram container creation failed (HTTP %s). %s" % (r.status_code, detail))
        
    try:
        payload = r.json()
        creation_id = payload.get("id")
        upload_uri = payload.get("uri")
    except Exception: 
        creation_id, upload_uri = None, None
        
    if not creation_id or not upload_uri:
        job["ig_upload_uncertain"] = False
        _persist(job, state, save_callback)
        raise InstagramUploadError("Instagram container response had no ID or URI")
        
    job["ig_creation_id"] = str(creation_id)
    _persist(job, state, save_callback)
    
    final_path = _ig_fix(final_path)
    file_size = os.path.getsize(final_path)
    class _ig_ok:
        status_code = 200
    upload_r = None
    last_err = None
    for _try in range(6):
        off = 0
        try:
            q = http.get(upload_uri, headers={"Authorization": "OAuth " + ig_token}, timeout=(15, 30))
            if q.status_code == 200:
                off = int(q.json().get("offset") or 0)
        except Exception:
            off = 0
        if off >= file_size:
            upload_r = _ig_ok()
            break
        try:
            with open(final_path, "rb") as f:
                f.seek(off)
                upload_r = http.post(upload_uri, headers={"Authorization": "OAuth " + ig_token, "offset": str(off), "file_size": str(file_size)}, data=f, timeout=(30, 600))
            if upload_r.status_code < 500:
                break
            last_err = "HTTP %s" % upload_r.status_code
        except requests.RequestException as e:
            last_err = repr(e)[:150]
            upload_r = None
        sleep_fn(6 * (_try + 1))
    if upload_r is None or upload_r.status_code >= 500:
        job["ig_upload_uncertain"] = False
        _persist(job, state, save_callback)
        raise InstagramUploadError("Instagram binary upload failed after 6 attempts: %s" % last_err)
        
    if upload_r.status_code not in (200, 201, 202):
        if upload_r.status_code >= 500: 
            raise InstagramUncertainError("Instagram binary upload returned server error")
        job["ig_upload_uncertain"] = False
        _persist(job, state, save_callback)
        raise InstagramUploadError("Instagram binary upload failed (HTTP %s) %s" % (upload_r.status_code, upload_r.text[:300]))
        
    job["ig_upload_uncertain"] = False
    _persist(job, state, save_callback)
    
    interval = float(poll_interval if poll_interval is not None else cfg.get("ig_poll_interval", 15))
    max_wait = float(poll_timeout if poll_timeout is not None else cfg.get("ig_poll_timeout", 1200))
    deadline = time.monotonic() + max(1, max_wait)
    status = None
    
    while time.monotonic() <= deadline:
        try:
            r = http.get(graph + "/" + quote(str(creation_id), safe=""), params={"fields": "status_code,status", "access_token": ig_token}, timeout=(15, 45))
        except requests.RequestException as e: 
            raise InstagramUploadError("Instagram processing status request failed") from e
            
        if r.status_code != 200: 
            raise InstagramUploadError("Instagram status check failed (HTTP %s)" % r.status_code)
            
        try:
            st = r.json()
            status = str(st.get("status_code") or "").upper()
        except Exception: 
            status, st = "", {}
            
        if status == "FINISHED": 
            break
        if status in ("ERROR", "EXPIRED"): 
            raise InstagramUploadError("Instagram container processing ended with %s: %s" % (status, st.get("status", "")))
        if status not in ("IN_PROGRESS", "PUBLISHED", ""): 
            raise InstagramUploadError("Instagram returned an unknown processing status")
            
        sleep_fn(max(0, interval))
    else: 
        raise InstagramUploadError("Instagram processing timed out before publish")
        
    if status != "FINISHED": 
        raise InstagramUploadError("Instagram container was not ready to publish")
        
    job["ig_publish_uncertain"] = True
    _persist(job, state, save_callback)
    
    try:
        r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media_publish", data={"creation_id": str(creation_id), "access_token": ig_token}, timeout=(20, 90))
    except requests.RequestException as e: 
        raise InstagramUncertainError("Instagram publish result is uncertain; no automatic retry") from e
        
    if r.status_code >= 500: 
        raise InstagramUncertainError("Instagram publish returned a server error; no automatic retry")
        
    if r.status_code not in (200, 201):
        job["ig_publish_uncertain"] = False
        _persist(job, state, save_callback)
        raise InstagramUploadError("Instagram publish failed definitively (HTTP %s)" % r.status_code)
        
    try: 
        media_id = r.json().get("id")
    except Exception: 
        media_id = None
        
    if not media_id: 
        raise InstagramUncertainError("Instagram publish response lacked media ID; no automatic retry")
        
    job["ig_media_id"] = str(media_id)
    job["ig_publish_uncertain"] = False
    _persist(job, state, save_callback)
    return str(media_id)


def publish_instagram_story(job, final_path, cfg, http=requests):
    """نشر الفيديو كقصة على إنستجرام"""
    ig_user_id = cfg.get("ig_user_id")
    # config.json بيستخدم fb_page_token. الاسم القديم page_token لسه مقبول.
    ig_token = cfg.get("fb_page_token") or cfg.get("page_token")
    if not ig_user_id or not ig_token: return None
    
    version = str(cfg.get("ig_api_version") or DEFAULT_GRAPH_VERSION).strip()
    if not version.startswith("v"): version = "v" + version
    graph = "https://graph.facebook.com/" + version
    
    # 1. إنشاء حاوية للقصة
    r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media", 
                  data={"media_type": "STORIES", "upload_type": "resumable", "access_token": ig_token}, timeout=(20, 60))
    if r.status_code not in (200, 201): return None
    resp = r.json()
    creation_id, upload_uri = resp.get("id"), resp.get("uri")
    if not creation_id or not upload_uri: return None
    
    # 2. رفع الفيديو
    file_size = os.path.getsize(final_path)
    try:
        with open(final_path, "rb") as f:
            upload_r = http.post(upload_uri, headers={"Authorization": "OAuth " + ig_token, "offset": "0", "file_size": str(file_size)}, data=f, timeout=(30, 300))
        if upload_r.status_code not in (200, 201, 202): return None
    except Exception: return None
    
    # 3. الانتظار حتى الجاهزية
    import time
    for _ in range(20):
        time.sleep(5)
        status_r = http.get(graph + "/" + quote(str(creation_id), safe=""), params={"fields": "status_code", "access_token": ig_token})
        if status_r.status_code == 200:
            st = status_r.json().get("status_code")
            if st == "FINISHED": break
            if st in ("ERROR", "EXPIRED"): return None
    
    # 4. النشر
    pub_r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media_publish", data={"creation_id": str(creation_id), "access_token": ig_token})
    if pub_r.status_code in (200, 201): return pub_r.json().get("id")
    return None


def _auto_cap(cfg):
    c = str(cfg.get("ig_caption") or "").strip()
    if c: return c
    try:
        import quote_lib as Q
        sc = Q.socials()
        return ("🤍 ألا بذكر الله تطمئن القلوب\n\nشاركها مع من تحب 🌿 واحفظها لتعود إليها\n\n📲 تابع %s على:\n🎵 تيك توك: %s\n📸 إنستجرام: %s\n▶️ يوتيوب: %s\n\n"
                "#أذكار #ذكر_الله #أذكار_المسلم #دعاء #إسلاميات #تعلم_واكتشف") % (sc["name"], Q._handle(sc["tiktok"]), Q._handle(sc["instagram"]), Q._handle(sc["youtube"]))
    except Exception:
        return "🤍 ألا بذكر الله تطمئن القلوب\n\n#أذكار #ذكر_الله #دعاء #تعلم_واكتشف"


def upload_instagram_reel(job, final_path, cfg, http=requests):
    """نشر الفيديو كـ Reel على إنستجرام باستخدام الرفع المباشر"""
    ig_user_id = cfg.get("ig_user_id")
    # config.json بيستخدم fb_page_token. الاسم القديم page_token لسه مقبول.
    ig_token = cfg.get("fb_page_token") or cfg.get("page_token")
    if not ig_user_id or not ig_token: return None
    
    version = str(cfg.get("ig_api_version") or DEFAULT_GRAPH_VERSION).strip()
    if not version.startswith("v"): version = "v" + version
    graph = "https://graph.facebook.com/" + version
    
    # 1. إنشاء حاوية للريل
    r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media", 
                  data=dict({"media_type": "REELS", "thumb_offset": "1500", "upload_type": "resumable", "access_token": ig_token},
                            **{"share_to_feed": "true"},  # IGFIX14
                            **{"caption": _auto_cap(cfg)[:2000]}), timeout=(20, 60))
    if r.status_code not in (200, 201): print("IGDBG create", r.status_code, r.text[:200], flush=True); return None
    resp = r.json()
    creation_id, upload_uri = resp.get("id"), resp.get("uri")
    if not creation_id or not upload_uri: return None
    
    # 2. رفع الفيديو
    file_size = os.path.getsize(final_path)
    try:
        with open(final_path, "rb") as f:
            upload_r = http.post(upload_uri, headers={"Authorization": "OAuth " + ig_token, "offset": "0", "file_size": str(file_size)}, data=f, timeout=(30, 300))
        if upload_r.status_code not in (200, 201, 202): print("IGDBG upload", upload_r.status_code, upload_r.text[:250], flush=True); return None
    except Exception as e: print("IGDBG upload exc", repr(e)[:150], flush=True); return None
    
    # 3. الانتظار حتى الجاهزية
    import time
    for _ in range(30):
        time.sleep(5)
        status_r = http.get(graph + "/" + quote(str(creation_id), safe=""), params={"fields": "status_code", "access_token": ig_token})
        if status_r.status_code == 200:
            st = status_r.json().get("status_code")
            if st == "FINISHED": break
            if st in ("ERROR", "EXPIRED"): print("IGDBG status", st, status_r.text[:300], flush=True); return None
            
    # 4. النشر
    pub_r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media_publish", data={"creation_id": str(creation_id), "access_token": ig_token})
    if pub_r.status_code in (200, 201): return pub_r.json().get("id")
    print("IGDBG publish", pub_r.status_code, pub_r.text[:250], flush=True)
    return None

# IGFIX14


def _ig_trim(path, max_sec=58):
    """يقص الفيديو لـ max_sec مع fade-out. يرجع (المسار, هل_اتعمل_نسخة)."""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", path],
                           capture_output=True, text=True, timeout=60)
        dur = float(r.stdout.strip())
        if dur <= max_sec:
            return path, False
        out = path + ".trim.mp4"
        fo = max_sec - 2
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-t", str(max_sec),
                        "-af", "afade=t=out:st=%s:d=2" % fo,
                        "-vf", "fade=t=out:st=%s:d=2" % fo,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-c:a", "aac", "-movflags", "+faststart", out],
                       check=True, timeout=1800)
        if os.path.getsize(out) > 10000:
            return out, True
        return path, False
    except Exception as e:
        print("IGDBG trim failed", repr(e)[:150], flush=True)
        return path, False


def _ig_wrap_trim(fn):
    def _w(job, final_path, cfg, *a, **k):
        p, made = _ig_trim(final_path, 58)
        try:
            return fn(job, p, cfg, *a, **k)
        finally:
            if made:
                try: os.remove(p)
                except Exception: pass
    _w.__name__ = fn.__name__
    return _w


upload_instagram_reel = _ig_wrap_trim(upload_instagram_reel)
publish_instagram_story = _ig_wrap_trim(publish_instagram_story)
