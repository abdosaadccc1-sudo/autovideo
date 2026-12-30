"""إنستجرام: ريلز بصورة عمودية، ستوري، وصور.

الملف ده كان اتنين: instagram_drive_uploader.py (التنفيذ الكامل) و
av/uploaders/instagram.py (غلاف رفيع). اتجمعوا هنا.

قواعد ثابتة:
- أي فيديو أطول من IG_MAX_SECONDS بيتخطى قبل أي طلب، والاستثناء
  InstagramSkipped بيرث من PermanentError، فمفيش إعادة محاولة ومفيش
  إشعار فشل. سطر واحد في اللوج. الاستثناء الوحيد: لو مرحلة المقاطع عملت
  مقاطع قصيرة من نفس الفيديو (job["clips"]) وكان ig_clips_enabled مفعّل،
  بنبعت أقوى مقطع بدل التخطي. المفتاح مقفول افتراضيًا.
- أي عملية ممكن تكون نجحت فعلاً بترمي InstagramUncertainError، وعمرها
  ما بتتعاد تلقائياً.
- نداء من غير state مابيكتبش على state.json (مسار فيديو القرآن).
- الريلز والستوري بيقصّوا لـ 58 ثانية قبل الرفع.
- الريلز والستوري: `media_publish` مايتنادىش غير لما الحاوية توصل `FINISHED`،
  والحالة بتتقرا قبل أي انتظار (الجاهزة من أول مرة بتعدي فورًا). النشر قبل
  كده بيرجع 9007/2207027 «الوسائط غير جاهزة».
"""
import os
import time
from urllib.parse import quote

import requests

from autovideo import config
from autovideo.upload_log import log_upload_error
from autovideo.errors import PermanentError


def _save_state(state):
    """استيراد متأخر لـautovideo.state.

    `autovideo.state` بيسحب `media/video.py` → `media/captions.py` → PIL، وأي
    أداة على إنستجرام (زي CLI الحذف والمعاينة) مش محتاجة Pillow أصلاً. الاستيراد
    كان في أول الملف، فكان بيوقّع التشغيل بـModuleNotFoundError: No module
    named 'PIL' قبل ما أي سطر يشتغل.
    """
    from autovideo.state import save as _save
    return _save(state)

DRIVE_API = "https://www.googleapis.com/drive/v3"
OAUTH_URL = "https://oauth2.googleapis.com/token"
DEFAULT_GRAPH_VERSION = config.DEFAULT_IG_API_VERSION

# أقصى طول فيديو بنبعته لإنستجرام. الحسابات المقيّدة بترفض الأطول من كده.
# لو الحد اتغير عند إنستجرام، ده الرقم الوحيد اللي يتعدل.
IG_MAX_SECONDS = 60

# طول الريلز والستوري بعد القص.
IG_TRIM_SECONDS = 58

# حالات حاوية إنستجرام من Graph: FINISHED جاهزة للنشر، ERROR/EXPIRED نهائية بفشل.
IG_READY_STATUS = "FINISHED"
IG_FAILED_STATUSES = ("ERROR", "EXPIRED")
# 9007 / 2207027 = «Media ID is not available» / «الوسائط غير جاهزة للنشر».
IG_NOT_READY_CODE = 9007
IG_NOT_READY_SUBCODE = 2207027

# استضافة مؤقتة لصور الحكمة: إنستجرام بيجيب الصورة من رابط عام، فالصورة
# لازم تبقى متاحة لحد ما ميتا تسحبها. الأولى بتمسح نفسها بعد 72 ساعة.
# إنستجرام بيجيب الصورة من رابط عام، وكل استضافة مجانية بترفض رفع السيرفرات
# (litterbox 500، catbox 412 Invalid uploader، envs.sh 404، 0x0.st 503).
# فمسار صور الحِكم بيتخطى بقصد وبيسجل السطر ده، والتخطي المقصود مش فشل.
PHOTO_HOST_UNAVAILABLE = (
    "INSTAGRAM: SKIPPED by configuration - Instagram needs a public image URL and "
    "every free host refuses the runner (litterbox 500, catbox 412, envs.sh 404, "
    "0x0.st 503). A host with an account is the user's decision; the quote photo "
    "goes to Facebook only until then.")


PHOTO_HOSTS = (
    ("https://litterbox.catbox.moe/resources/internals/api.php",
     {"reqtype": "fileupload", "time": "72h"}, "fileToUpload"),
    # catbox الدائم: نفس الـAPI، بس الصورة بتفضل موجودة (مش 72 ساعة).
    ("https://catbox.moe/user/api.php",
     {"reqtype": "fileupload"}, "fileToUpload"),
    # envs.sh بديل المضيف القديم اللي بقى بيرفض رفع البوتات بـ503.
    ("https://envs.sh", {}, "file"),
    ("https://0x0.st", {}, "file"),
)


class InstagramUploadError(Exception):
    """خطأ في المسار آمن ومفيش إعادة محاولة؛ راجع حالة المهمة المحفوظة."""


class InstagramUncertainError(InstagramUploadError):
    """عملية بعيدة ممكن تكون نجحت؛ متتعادش تلقائياً أبداً."""


class InstagramSkipped(PermanentError):
    """الفيديو أطول من IG_MAX_SECONDS، فاتخطى من غير أي محاولة رفع.

    مش خطأ: مفيش إعادة محاولة، ومفيش عدّاد فشل، ومفيش إشعار فشل.
    """


def _ig_limit(cfg):
    """حد طول فيديو إنستجرام: من الإعدادات (ig_max_seconds)، وإلا الرقم الثابت."""
    try:
        from autovideo.clips import ig_max_seconds
        return ig_max_seconds(cfg)
    except Exception as e:
        print("Instagram limit from config skipped:", repr(e)[:120], flush=True)
        return IG_MAX_SECONDS


def _reel_clip(job, limit, cfg):
    """مقطع قصير جاهز من نفس الفيديو، طوله في حدود الحد.

    ده اللي بيحوّل حد الـ60 ثانية من حيطة لقناة: بدل ما نتخطى إنستجرام،
    بنبعت أقوى مقطع من الفيديو الطويل. لو مفيش مقاطع، أو المفتاح
    ig_clips_enabled مقفول، السلوك القديم (تخطي) زي ما هو.
    """
    try:
        from autovideo.clips import ig_clips_enabled, reel_clip
    except Exception as e:
        print("Instagram clip lookup failed:", repr(e)[:120], flush=True)
        return None
    if not ig_clips_enabled(cfg):
        # المقاطع بتتعمل وتتسجل، بس أول واحد لازم حد يشوفه قبل النشر
        if (job or {}).get("clips"):
            print("Instagram: %d clip(s) ready but ig_clips_enabled is off - "
                  "skipping the long video as before" % len(job["clips"]), flush=True)
        return None
    return reel_clip(job, limit)


def _persist(job, state, save_callback):
    state["job"] = job
    (save_callback or (lambda s: None))(state)


# ---------- Google Drive المؤقت (تنظيف الملفات القديمة) ----------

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
    """يعيد محاولة التنظيف بس؛ الدالة دي عمرها ما بتنشر على إنستجرام."""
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


# ---------- الكابشن ----------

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


# ---------- تحويل الفيديو ----------

def _probe(path, sel, keys):
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", sel, "-show_entries",
                        "stream=" + keys, "-of", "default=nw=1", path],
                       capture_output=True, text=True, timeout=60)
    d = {}
    for line in r.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def _duration(path):
    """طول الفيديو بالثواني، أو None لو مقدرناش نقيسه."""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", path],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return None


def _fix(path):
    """يجهّز نسخة مناسبة لريلز إنستجرام: عمودي 9:16 (خلفية مموّهة للفيديو
    الأفقي)، H.264 yuv420p، صوت AAC 48k. لو فشل التحويل بيرجع الملف الأصلي."""
    import subprocess
    try:
        v = _probe(path, "v:0", "width,height,pix_fmt")
        a = _probe(path, "a:0", "sample_rate")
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


# ---------- حساب إنستجرام من الصفحة ----------

def resolve_ig_user_id(cfg, http=requests, log=print):
    """(حساب إنستجرام، مصدره): من الصفحة وقت النشر، وإلا ig_user_id المثبّت.

    الحساب المرتبط بالصفحة هو المصدر: ربط حساب جديد على الصفحة يكفي، من غير
    أي تعديل في الإعدادات. ig_user_id في config.json بيفضل شغال كتثبيت يدوي.
    """
    pinned = str(config.ig_user_id(cfg) or "").strip()
    if pinned:
        log("Instagram account: %s (pinned in config)" % pinned)
        return pinned, "pinned"
    page_id = str(config.page_id(cfg) or "").strip()
    token = str(config.page_token(cfg) or "").strip()
    if not page_id or not token:
        return "", "no page id or page token"
    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)
    try:
        r = http.get(graph + "/" + quote(str(page_id), safe=""),
                     params={"fields": "instagram_business_account",
                             "access_token": token},
                     timeout=20)
        data = r.json() if hasattr(r, "json") else {}
    except Exception as e:
        log("Instagram account lookup failed: %s" % (repr(e)[:120],))
        return "", "account lookup failed"
    account = str(((data or {}).get("instagram_business_account") or {}).get("id") or "")
    if account:
        log("Instagram account: %s (linked to page %s)" % (account, page_id))
        return account, "page"
    return "", "no Instagram account linked to the page"


# ---------- المسار الكامل للريل ----------

def deliver(job, final_path, state, cfg, save_callback=None, http=requests,
            sleep_fn=time.sleep, poll_interval=None, poll_timeout=None):
    """ينشر ريل على إنستجرام: حاوية، رفع، صبر لحد الجاهزية، نشر.

    الأسماء القديمة محفوظة عشان المسار الرئيسي والاختبارات: الدالة دي كانت
    instagram_drive_uploader.upload_instagram.
    """
    if job.get("ig_media_id"):
        return job["ig_media_id"]
    if job.get("ig_publish_uncertain"):
        raise InstagramUncertainError("Instagram delivery is marked uncertain; manual reconciliation required")
    # العلامة القديمة (محاولة رفع سابقة نتيجتها مش معروفة) مابتتمسحش هنا:
    # مسحها قبل أي دليل جديد بيضيّع السجل لو العملية ماتت في النص. بتتحول
    # لـTrue قبل الرفع الجديد (تحت)، وبتتصفّر بس بعد نتيجة مؤكدة: رفض واضح
    # (4xx) أو رفع كامل نجح.
    if job.get("drive_cleanup_pending"):
        if not cleanup_pending(job, state, cfg, save_callback, http):
            raise InstagramUploadError("Previous Drive cleanup is still pending")
    if not os.path.isfile(final_path):
        raise InstagramUploadError("Final video file is missing")

    ig_user_id, ig_source = resolve_ig_user_id(cfg, http=http)
    ig_token = config.page_token(cfg)
    if not ig_user_id:
        # مش خطأ: الصفحة نفسها ملهاش حساب مرتبط، فبنعديها برسالة واضحة
        raise InstagramSkipped("Instagram skipped: %s" % ig_source)
    if not ig_token:
        raise InstagramUploadError("Instagram account settings are incomplete")

    # فيديو أطول من الحد: بنبعت مقطع قصير منه لو عندنا واحد جاهز، وإلا بنتخطاه
    # قبل أي طلب (زي الأول). لو مقدرناش نقيس الطول بنكمّل عادي.
    _dur = _duration(final_path)
    _limit = _ig_limit(cfg)
    if _dur is not None and _dur > _limit:
        _clip = _reel_clip(job, _limit, cfg)
        if not _clip:
            raise InstagramSkipped(
                "Instagram skipped: %s is %.1fs, over the %ds limit"
                % (os.path.basename(final_path), _dur, _limit))
        print("INSTAGRAM: %s is %.1fs, over the %ds limit - publishing the %.1fs clip %s"
              % (os.path.basename(final_path), _dur, _limit, _clip["seconds"],
                 os.path.basename(_clip["path"])), flush=True)
        final_path = _clip["path"]

    caption = build_caption(job)
    _persist(job, state, save_callback)

    job["ig_upload_uncertain"] = True
    _persist(job, state, save_callback)

    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)

    try:
        r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media",
                      data={"media_type": "REELS", "thumb_offset": "1500", "share_to_feed": "true",
                            "upload_type": "resumable", "caption": caption, "access_token": ig_token},
                      timeout=(20, 60))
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

    _unfixed_path = final_path
    final_path = _fix(final_path)
    try:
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
                    upload_r = http.post(upload_uri,
                                         headers={"Authorization": "OAuth " + ig_token,
                                                  "offset": str(off), "file_size": str(file_size)},
                                         data=f, timeout=(30, 600))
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
            raise InstagramUploadError("Instagram binary upload failed (HTTP %s) %s"
                                       % (upload_r.status_code, upload_r.text[:300]))

        job["ig_upload_uncertain"] = False
        _persist(job, state, save_callback)

        interval = float(poll_interval if poll_interval is not None else cfg.get("ig_poll_interval", 15))
        max_wait = float(poll_timeout if poll_timeout is not None else cfg.get("ig_poll_timeout", 1200))
        deadline = time.monotonic() + max(1, max_wait)
        status = None

        while time.monotonic() <= deadline:
            try:
                r = http.get(graph + "/" + quote(str(creation_id), safe=""),
                             params={"fields": "status_code,status", "access_token": ig_token},
                             timeout=(15, 45))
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
                raise InstagramUploadError("Instagram container processing ended with %s: %s"
                                           % (status, st.get("status", "")))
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
            r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media_publish",
                          data={"creation_id": str(creation_id), "access_token": ig_token},
                          timeout=(20, 90))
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
    finally:
        # _fix بيكتب نسخة مؤقتة (final.mp4.ig.mp4). بنمسحها بعد الرفع،
        # نجح أو فشل، زي ما _wrap_trim بيعمل.
        if final_path != _unfixed_path:
            try:
                os.remove(final_path)
            except OSError:
                pass


def upload_instagram(job, video_path, st=None, save_callback=None, cfg=None, **kw):
    """الواجهة اللي بيستخدمها المسار الرئيسي ورفع المنصات.

    لو مفيش state (زي quran_video.py) مش بنكتب أي حاجة على القرص، نفس سلوك
    مرفوعي فيسبوك ويوتيوب. قبل كده كان بيكتب {"job": job} على state.json
    بتاع الفيديوهات الطويلة، فبيمسح المهمة اللي شغالة.
    """
    cfg = config.CFG if cfg is None else cfg
    if st is None:
        st, save_callback = {"job": job}, (lambda s: None)
    return deliver(job, video_path, st, cfg,
                   save_callback=save_callback or _save_state, **kw)


# ---------- الستوري والريل (مسارات الأذكار) ----------

def _trim(path, max_sec=IG_TRIM_SECONDS):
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
        print("IG trim failed", repr(e)[:150], flush=True)
        return path, False


def _wrap_trim(fn):
    def _w(job, final_path, cfg, *a, **k):
        p, made = _trim(final_path, IG_TRIM_SECONDS)
        try:
            return fn(job, p, cfg, *a, **k)
        finally:
            if made:
                try:
                    os.remove(p)
                except Exception:
                    pass
    _w.__name__ = fn.__name__
    return _w


def _auto_cap(cfg):
    c = str(cfg.get("ig_caption") or "").strip()
    if c:
        return c
    try:
        import quote_lib as Q
        sc = Q.socials()
        return ("🤍 ألا بذكر الله تطمئن القلوب\n\nشاركها مع من تحب 🌿 واحفظها لتعود إليها\n\n📲 تابع %s على:\n🎵 تيك توك: %s\n📸 إنستجرام: %s\n▶️ يوتيوب: %s\n\n"
                "#أذكار #ذكر_الله #أذكار_المسلم #دعاء #إسلاميات #حكايات_النور") % (
            sc["name"], Q._handle(sc["tiktok"]), Q._handle(sc["instagram"]), Q._handle(sc["youtube"]))
    except Exception:
        return "🤍 ألا بذكر الله تطمئن القلوب\n\n#أذكار #ذكر_الله #دعاء #حكايات_النور"


def _say(msg):
    """سطر لوج فوري، زي باقي أسطر الملف."""
    print(msg, flush=True)


def _container_status(creation_id, graph, ig_token, http=requests):
    """حالة حاوية إنستجرام من Graph: (status, why_not).

    status = None معناها إن قراءة الحالة نفسها فشلت (شبكة/HTTP)، ودي مش
    حالة نهائية.
    """
    try:
        r = http.get(graph + "/" + quote(str(creation_id), safe=""),
                     params={"fields": "status_code", "access_token": ig_token},
                     timeout=(15, 45))
    except Exception as e:
        return None, repr(e)[:200]
    if getattr(r, "status_code", 0) != 200:
        return None, "HTTP %s" % getattr(r, "status_code", None)
    try:
        data = r.json() or {}
    except Exception:
        return None, "رد مش JSON"
    return str(data.get("status_code") or "").upper(), None


def _wait_container_ready(creation_id, graph, ig_token, what, http=requests,
                          max_polls=20, poll_seconds=5.0, sleep_fn=None,
                          log=_say):
    """يستنى حاوية إنستجرام لحد FINISHED قبل media_publish.

    بيرجع (state, status)، والـstate واحدة من finished / error / timeout.
    الحالة بتتقرا **قبل** أي انتظار، فالحاوية الجاهزة من أول قراءة بتعدي
    فورًا من غير نوم (قبل كده كان فيوم دائمًا 5 ثواني).
    """
    sleep_fn = sleep_fn or time.sleep
    polls = max(1, int(max_polls))
    status = None
    for n in range(1, polls + 1):
        status, why = _container_status(creation_id, graph, ig_token, http=http)
        if status == IG_READY_STATUS:
            if n > 1:
                log("%s: الحاوية %s جاهزة (FINISHED) بعد %d قراءة"
                    % (what, creation_id, n))
            return "finished", status
        if status in IG_FAILED_STATUSES:
            log("%s: الحاوية %s خلصت بـ%s - مش هننشر" % (what, creation_id, status))
            return "error", status
        if status is None:
            log("%s: قراءة حالة %s فشلت (%s) - محاولة %d/%d"
                % (what, creation_id, why, n, polls))
        elif n == 1:
            log("%s: الحاوية %s لسه %s - بنستنى"
                % (what, creation_id, status or "بدون حالة"))
        if n < polls:
            sleep_fn(poll_seconds)
    log("%s: الحاوية %s ما وصلتش FINISHED بعد %d قراءة (آخر حالة: %s)"
        % (what, creation_id, polls, status or "مقروءة"))
    return "timeout", status


def _publish_ready_container(ig_user_id, creation_id, graph, ig_token, what,
                             http=requests, max_attempts=3, poll_seconds=5.0,
                             sleep_fn=None, log=_say):
    """media_publish لحاوية جاهزة، بإعادة محاولة محدودة على «مش جاهزة» بس.

    الرد 400/9007 معناه إن مفيش حاجة اتنشرت، فنفس الـcreation_id ينفع
    يتنشر تاني من غير خطر بوست مكرر. أي خطأ تاني محاولة واحدة وخلاص.
    """
    sleep_fn = sleep_fn or time.sleep
    limit = max(1, int(max_attempts))
    attempts = 0
    while True:
        attempts += 1
        try:
            r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media_publish",
                          data={"creation_id": str(creation_id), "access_token": ig_token},
                          timeout=(20, 90))
        except Exception as e:
            log("%s: media_publish رفع استثناء - %s" % (what, repr(e)[:200]))
            return None
        try:
            body = r.json() or {}
        except Exception:
            body = {}
        if getattr(r, "status_code", 0) in (200, 201) and (body or {}).get("id"):
            if attempts > 1:
                log("%s: اتنشر %s بعد %d محاولة" % (what, body["id"], attempts))
            return body["id"]
        err = (body or {}).get("error") or {}
        not_ready = (err.get("code") == IG_NOT_READY_CODE
                     or err.get("error_subcode") == IG_NOT_READY_SUBCODE)
        if not_ready and attempts < limit:
            log("%s: media_publish رجع «الوسائط مش جاهزة» (كود %s/%s) - محاولة %d/%d"
                % (what, err.get("code"), err.get("error_subcode"), attempts, limit))
            sleep_fn(poll_seconds)
            continue
        log("%s: media_publish فشل (HTTP %s، كود %s) بعد %d محاولة - %s"
            % (what, getattr(r, "status_code", None), err.get("code"), attempts,
               str(err.get("message") or "")[:200]))
        return None


def publish_instagram_story(job, final_path, cfg, http=requests):
    """نشر الفيديو كقصة على إنستجرام"""
    ig_user_id, why = resolve_ig_user_id(cfg, http=http)
    ig_token = config.page_token(cfg)
    if not ig_user_id or not ig_token:
        print("تخطي ستوري إنستجرام: %s" % (why or "بيانات الحساب غير موجودة"),
              flush=True)
        return None

    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)

    # 1. إنشاء حاوية للقصة
    r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media",
                  data={"media_type": "STORIES", "upload_type": "resumable", "access_token": ig_token},
                  timeout=(20, 60))
    if r.status_code not in (200, 201):
        return None
    resp = r.json()
    creation_id, upload_uri = resp.get("id"), resp.get("uri")
    if not creation_id or not upload_uri:
        return None

    # 2. رفع الفيديو
    file_size = os.path.getsize(final_path)
    try:
        with open(final_path, "rb") as f:
            upload_r = http.post(upload_uri, headers={"Authorization": "OAuth " + ig_token,
                                                      "offset": "0", "file_size": str(file_size)},
                                 data=f, timeout=(30, 300))
        if upload_r.status_code not in (200, 201, 202):
            return None
    except Exception:
        return None

    # 3. الانتظار حتى الجاهزية: FINISHED بس، وقراءة الحالة قبل أي انتظار.
    state, status = _wait_container_ready(creation_id, graph, ig_token, "ستوري إنستجرام",
                                          http=http)
    if state != "finished":
        print("تخطي ستوري إنستجرام: الحاوية ما وصلتش FINISHED (%s)"
              % (status or "قراءة الحالة فشلت"), flush=True)
        return None

    # 4. النشر
    return _publish_ready_container(ig_user_id, creation_id, graph, ig_token,
                                    "ستوري إنستجرام", http=http)


def upload_instagram_reel(job, final_path, cfg, http=requests):
    """نشر الفيديو كـ Reel على إنستجرام باستخدام الرفع المباشر"""
    ig_user_id, why = resolve_ig_user_id(cfg, http=http)
    ig_token = config.page_token(cfg)
    if not ig_user_id or not ig_token:
        print("تخطي ريل إنستجرام: %s" % (why or "بيانات الحساب غير موجودة"),
              flush=True)
        log_upload_error("instagram", job, None, "no_account",
                         why or "بيانات الحساب غير موجودة")
        return None

    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)

    # 1. إنشاء حاوية للريل
    r = http.post(graph + "/" + quote(str(ig_user_id), safe="") + "/media",
                  data=dict({"media_type": "REELS", "thumb_offset": "1500",
                             "upload_type": "resumable", "access_token": ig_token},
                            **{"share_to_feed": "true"},
                            **{"caption": _auto_cap(cfg)[:2000]}), timeout=(20, 60))
    if r.status_code not in (200, 201):
        print("IGDBG create", r.status_code, r.text[:200], flush=True)
        log_upload_error("instagram", job, r.status_code, "container_failed",
                         r.text[:400])
        return None
    resp = r.json()
    creation_id, upload_uri = resp.get("id"), resp.get("uri")
    if not creation_id or not upload_uri:
        # رد 200 من غير id/uri: كان بيرجع None في صمت والسلوت يتسجل من غير سبب.
        print("IGDBG create: رد من غير id/uri", flush=True)
        log_upload_error("instagram", job, r.status_code, "no_media_id",
                         "رد إنشاء الحاوية من غير id/uri: %s" % (r.text[:200],))
        return None

    # 2. رفع الفيديو
    file_size = os.path.getsize(final_path)
    try:
        with open(final_path, "rb") as f:
            upload_r = http.post(upload_uri, headers={"Authorization": "OAuth " + ig_token,
                                                      "offset": "0", "file_size": str(file_size)},
                                 data=f, timeout=(30, 300))
        if upload_r.status_code not in (200, 201, 202):
            print("IGDBG upload", upload_r.status_code, upload_r.text[:250], flush=True)
            log_upload_error("instagram", job, upload_r.status_code, "upload_failed",
                             upload_r.text[:400])
            return None
    except Exception as e:
        print("IGDBG upload exc", repr(e)[:150], flush=True)
        log_upload_error("instagram", job, None, "exception: %s" % type(e).__name__,
                         str(e)[:400])
        return None

    # 3. الانتظار حتى الجاهزية: FINISHED بس، وقراءة الحالة قبل أي انتظار.
    state, status = _wait_container_ready(creation_id, graph, ig_token, "ريل إنستجرام",
                                          http=http, max_polls=30)
    if state != "finished":
        print("تخطي ريل إنستجرام: الحاوية ما وصلتش FINISHED (%s)"
              % (status or "قراءة الحالة فشلت"), flush=True)
        log_upload_error("instagram", job, None, "container_not_ready",
                         "الحاوية ما وصلتش FINISHED: %s" % (status or "قراءة الحالة فشلت",))
        return None

    # 4. النشر
    return _publish_ready_container(ig_user_id, creation_id, graph, ig_token,
                                    "ريل إنستجرام", http=http)


upload_instagram_reel = _wrap_trim(upload_instagram_reel)
publish_instagram_story = _wrap_trim(publish_instagram_story)


# ---------- صور إنستجرام ----------

def upload_instagram_photo(job, image_path, st=None, save_callback=None, cfg=None):
    """يرفع صورة على إنستجرام كبوست (يحتاج رابط عام مؤقت)."""
    cfg = config.CFG if cfg is None else cfg
    ig_user_id, why = resolve_ig_user_id(cfg)
    ig_token = config.page_token(cfg)
    if not ig_user_id or not ig_token:
        print("تخطي صورة إنستجرام: %s" % (why or "بيانات الحساب غير موجودة"))
        return None

    # 1. نرفع الصورة على استضافة مؤقتة (محاولات + احتياطي)
    print("⏳ جاري رفع الصورة على سيرفر مؤقت لإنستجرام...")
    public_url, errs = None, []
    for url, data, field in PHOTO_HOSTS:
        try:
            with open(image_path, "rb") as fh:
                r_host = requests.post(url, data=data, files={field: fh}, timeout=60,
                                       headers={"User-Agent": "Mozilla/5.0"})
            t = r_host.text.strip()
            if r_host.ok and t.startswith("http"):
                public_url = t
                break
            errs.append("%s: %s %s" % (url.split("/")[2], r_host.status_code, t[:60]))
        except Exception as e:
            errs.append("%s: %s" % (url.split("/")[2], repr(e)[:60]))
        time.sleep(2)
    if not public_url:
        print("❌ فشل رفع الصورة لكل الاستضافات:", " | ".join(errs))
        return None

    # 2. نطلب من إنستجرام ينشئ حاوية للصورة
    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)

    caption = job.get("quote_text", "حكمة اليوم") + "\n\n#حكايات_النور"

    try:
        r_media = requests.post(f"{graph}/{ig_user_id}/media", data={
            "image_url": public_url,
            "caption": caption,
            "access_token": ig_token
        }, timeout=60)
        if not r_media.ok:
            print("❌ إنستجرام رفض إنشاء حاوية الصورة:", r_media.text[:150])
            return None
        creation_id = r_media.json().get("id")

        # 3. ننشر الحاوية
        time.sleep(3)  # نستنى شوية عشان إنستجرام يجهز الصورة
        r_pub = requests.post(f"{graph}/{ig_user_id}/media_publish", data={
            "creation_id": creation_id,
            "access_token": ig_token
        }, timeout=60)
        if r_pub.ok:
            print("✅ Instagram quote photo published:", r_pub.json().get("id"))
            return r_pub.json().get("id")
        else:
            print("❌ إنستجرام رفض نشر الصورة:", r_pub.text[:150])
    except Exception as e:
        print("❌ Instagram photo upload error:", repr(e)[:100])
    return None


# ---------- حذف ميديا بتقرير كامل ----------
# الخطوة القديمة (حادثة الفيديو اللي اتنشر بالغلط) فشلت من غير أي دليل في اللوج:
# لا كود الخطأ ولا نوعه ولا نتيجة كل فيديو. الدالة دي بتسجّل كل ده، ومابتلمسش
# أي حاجة غير لما تتطلب منها صريح (dry_run=False).

def _iso(ts=None):
    """وقت مقروء بالثواني، بتوقيت UTC."""
    ts = time.time() if ts is None else ts
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _graph_base(cfg):
    return "https://graph.facebook.com/" + config.ig_api_version(cfg)


def _error_fields(data):
    """حقول الخطأ الكاملة من جسم رد Graph: code/type/message/subcode + رسائل المستخدم."""
    err = (data or {}).get("error") or {}
    return {
        "code": err.get("code"),
        "error_type": err.get("type"),
        "message": err.get("message"),
        "subcode": err.get("error_subcode"),
        "user_title": err.get("error_user_title"),
        "user_msg": err.get("error_user_msg"),
        "fbtrace_id": err.get("fbtrace_id"),
    }


def delete_media(media_ids, cfg=None, http=requests, dry_run=True, log=print, now=None):
    """يحذف media ids على إنستجرام ويسجّل نتيجة كل واحد كاملة.

    dry_run افتراضي: مفيش DELETE حقيقي غير لما dry_run=False صراحة.
    التقرير: {"dry_run", "started", "finished", "results": [...]}، وكل نتيجة فيها
    media_id، ok، dry_run، status_code، code، error_type، message، subcode،
    user_title، user_msg، fbtrace_id، at.
    """
    cfg = config.CFG if cfg is None else cfg
    now = now or time.time
    ids = [str(i).strip() for i in (media_ids or []) if str(i).strip()]
    token = str(config.page_token(cfg) or "").strip()
    started = _iso(now())
    results = []
    for media_id in ids:
        rec = {"media_id": media_id, "dry_run": bool(dry_run), "ok": False,
               "status_code": None, "code": None, "error_type": None, "message": None,
               "subcode": None, "user_title": None, "user_msg": None,
               "fbtrace_id": None, "at": _iso(now())}
        if dry_run:
            rec["ok"] = True
            rec["message"] = "dry run - not deleted"
            log("IG DELETE dry-run: %s - would be deleted, nothing sent" % media_id)
            results.append(rec)
            continue
        if not token:
            rec["message"] = "no page token in config"
            log("IG DELETE %s: FAILED - %s" % (media_id, rec["message"]))
            results.append(rec)
            continue
        try:
            r = http.delete(_graph_base(cfg) + "/" + quote(media_id, safe=""),
                            params={"access_token": token}, timeout=(15, 45))
            rec["status_code"] = getattr(r, "status_code", None)
            try:
                data = r.json() or {}
            except Exception:
                data = {}
            if 200 <= int(rec["status_code"] or 0) < 300:
                rec["ok"] = True
                log("IG DELETE %s: OK (status %s)" % (media_id, rec["status_code"]))
            else:
                rec.update(_error_fields(data))
                log("IG DELETE %s: FAILED status=%s code=%s type=%s subcode=%s "
                    "message=%s" % (media_id, rec["status_code"], rec["code"],
                                    rec["error_type"], rec["subcode"], rec["message"]))
                if rec["user_msg"] or rec["user_title"]:
                    log("IG DELETE %s: user_title=%s user_msg=%s"
                        % (media_id, rec["user_title"], rec["user_msg"]))
        except Exception as e:
            rec["message"] = repr(e)[:300]
            log("IG DELETE %s: FAILED exception %s" % (media_id, rec["message"]))
        results.append(rec)
    return {"dry_run": bool(dry_run), "started": started,
            "finished": _iso(now()), "results": results}


def _since_epoch(value):
    if not value:
        return 0
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(str(value), fmt)) - time.timezone
        except ValueError:
            continue
    return 0


def _epoch_from_iso(value):
    try:
        return time.mktime(time.strptime(str(value)[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except Exception:
        return 0


def _plays(account, media_id, cfg, http):
    """(عدد المشاهدات، سبب الرفض) لمنشور واحد."""
    token = str(config.page_token(cfg) or "").strip()
    try:
        r = http.get(_graph_base(cfg) + "/" + quote(str(media_id), safe="") + "/insights",
                     params={"metric": "plays", "access_token": token}, timeout=(15, 45))
        data = r.json() or {}
        if getattr(r, "status_code", 200) >= 400:
            return None, str(_error_fields(data).get("message") or r.status_code)[:200]
        for row in data.get("data") or []:
            values = row.get("values") or []
            if values:
                return values[0].get("value"), None
        return None, "no plays value in the insights response"
    except Exception as e:
        return None, repr(e)[:200]


def _caption_head(caption, width=80):
    """أول سطر من الكابشن، مقصوص، عشان القايمة تتقرا في اللوج والتقرير."""
    first = str(caption or "").strip().splitlines()
    text = first[0].strip() if first else ""
    return text[:width]


def list_media(cfg=None, since=None, http=requests, log=print, limit=50, max_pages=5,
               with_plays=True):
    """ميديا الحساب (أحدث الأول) مع عدد المشاهدات لو متاح.

    since = "YYYY-MM-DD" أو "YYYY-MM-DD HH:MM"؛ الأقدم منه بيتشال. plays بييجي
    من insights؛ ولو إنستجرام رفض، plays=None وسبب الرفض في plays_error بدل ما
    الفيديو يتشال من غير تفسير.
    """
    cfg = config.CFG if cfg is None else cfg
    token = str(config.page_token(cfg) or "").strip()
    if not token:
        raise InstagramUploadError("no page token in config")
    account, _src = resolve_ig_user_id(cfg, http=http, log=log)
    if not account:
        raise InstagramUploadError("no Instagram account linked to the page")
    base = _graph_base(cfg)
    since_ts = _since_epoch(since)
    out, url, pages = [], base + "/" + quote(account, safe="") + "/media", 0
    # caption مع الـfields: القايمة نفسها مفيدة من غير أي insights.
    params = {"fields": "id,media_type,media_product_type,timestamp,permalink,caption",
              "limit": str(limit), "access_token": token}
    while url and pages < max_pages:
        r = http.get(url, params=params, timeout=(15, 45))
        data = r.json() or {}
        if getattr(r, "status_code", 200) >= 400:
            raise InstagramUploadError("media list failed: %s"
                                       % (_error_fields(data).get("message"),))
        for item in data.get("data") or []:
            ts = _epoch_from_iso(item.get("timestamp"))
            if since_ts and ts and ts < since_ts:
                continue
            item = dict(item)
            item["caption_head"] = _caption_head(item.get("caption"))
            if with_plays:
                item["plays"], item["plays_error"] = _plays(account, item.get("id"), cfg, http)
            else:
                # --list: مفيش أي محاولة قراءة مشاهدات (الـinsights محتاجة صلاحية).
                item["plays"], item["plays_error"] = None, "not requested"
            out.append(item)
        url = (data.get("paging") or {}).get("next")
        params = None
        pages += 1
    log("IG MEDIA: %d item(s) since %s" % (len(out), since or "the beginning"))
    return out


def media_rows(items):
    """سطور التقرير لكل منشور: id، وقت، أول سطر كابشن، النوع."""
    rows = []
    for item in items or []:
        rows.append({
            "id": item.get("id"),
            "timestamp": item.get("timestamp"),
            "media_type": item.get("media_type"),
            "media_product_type": item.get("media_product_type"),
            "caption_head": item.get("caption_head") or "",
            "permalink": item.get("permalink") or "",
            "plays": item.get("plays"),
            "plays_error": item.get("plays_error"),
        })
    return rows


def write_report(report, path):
    """يكتب تقرير الحذف JSON على المسار، ويرجّع المسار."""
    import json as _json
    directory = os.path.dirname(str(path) or "")
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        _json.dump(report, fh, ensure_ascii=False, indent=2)
    return path


def main(argv=None):
    """CLI: تقرير حذف/معاينة. dry-run افتراضي، والحذف الحقيقي محتاج --yes."""
    import argparse
    import json as _json
    ap = argparse.ArgumentParser(description="Instagram media delete report (dry-run by default)")
    ap.add_argument("--ids", default="", help="media ids مفصولة بفواصل")
    ap.add_argument("--ids-file", default="", help="ملف فيه id في كل سطر")
    ap.add_argument("--zero-views", action="store_true", help="اختار المنشورات اللي مشاهداتها صفر")
    ap.add_argument("--list", action="store_true",
                    help="سجّل قايمة المنشورات في التقرير من غير أي قراءة مشاهدات")
    ap.add_argument("--since", default="", help="أقدم تاريخ مقبول: YYYY-MM-DD أو YYYY-MM-DD HH:MM")
    ap.add_argument("--report", default="work/ig-delete-report.json", help="مسار تقرير JSON")
    ap.add_argument("--yes", action="store_true", help="حذف حقيقي (من غير كده dry-run)")
    ap.add_argument("--json", action="store_true", help="اطبع التقرير كامل على stdout")
    args = ap.parse_args(argv)
    ids = [x.strip() for x in str(args.ids or "").split(",") if x.strip()]
    if args.ids_file and os.path.isfile(args.ids_file):
        with open(args.ids_file, encoding="utf-8") as fh:
            ids += [line.strip() for line in fh if line.strip() and not line.startswith("#")]
    media = []
    if args.list or args.zero_views:
        media = list_media(since=args.since, with_plays=not args.list)
        for row in media_rows(media):
            print("IG MEDIA %s | %s | %s | %s"
                  % (row["id"], row["timestamp"], row["media_type"], row["caption_head"]))
    if args.zero_views:
        for item in media:
            if item.get("plays") is None:
                print("IG PICK skip %s - plays unknown: %s"
                      % (item.get("id"), item.get("plays_error")))
                continue
            if item.get("plays") == 0:
                if item["id"] not in ids:
                    ids.append(item["id"])
                print("IG PICK %s - 0 plays - %s" % (item["id"], item.get("permalink") or ""))
    report = delete_media(ids, dry_run=not args.yes)
    report["selected_by"] = {"ids": args.ids or "", "ids_file": args.ids_file,
                             "zero_views": bool(args.zero_views),
                             "list": bool(args.list), "since": args.since}
    if media:
        # القايمة الكاملة في التقرير: id ووقت وأول سطر كابشن والنوع
        report["media"] = media_rows(media)
    write_report(report, args.report)
    print("IG DELETE REPORT: %s (%d id(s), dry_run=%s)"
          % (args.report, len(report["results"]), report["dry_run"]))
    if args.json:
        print(_json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(r.get("ok") for r in report["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
