"""نشر صورة الحكمة على إنستجرام برابط من فرع الشرائح في نفس الريبو.

إنستجرام بيجيب الصورة من رابط عام. المسار القديم (upload_instagram_photo)
كان بيجرّب استضافات مجانية (litterbox، catbox، envs.sh، 0x0.st) وكلها بترفض
السيرفر، فكان في quotes/auto.py تخطية ثابتة بتقول «إنستجرام مقفول».

الحجة دي بقت قديمة: بقى فيه carousel/host.py بيرفع الصور على branch
carousel-assets ويرجّع روابط raw عامة، والكاروسيل بينشر بيها فعلاً. الملف
ده بيعمل نفس الحاجة لصورة واحدة: يرفعها، ياخد الرابط، وينشر البوست.

قاعدة الرفع اللي اتقررت ٣٠ ديسمبر: أي مسار بيرجع من غير معرّف لازم يسيب صف
خطأ صريح في upload_errors.jsonl، عشان «run أخضر» ما يبقاش معناه «نشر».
"""
import time

import requests

from autovideo import config
from autovideo.publish import instagram
from autovideo.upload_log import log_upload_error

CAPTION_SUFFIX = "#حكايات_النور"


def _caption(job):
    text = str((job or {}).get("quote_text") or "حكمة اليوم").strip()
    return "%s\n\n%s" % (text, CAPTION_SUFFIX)


def _graph(cfg):
    return "https://graph.facebook.com/" + config.ig_api_version(cfg)


def _wait_container(graph, creation_id, token, http=requests, log=print,
                    poll_seconds=3.0, tries=15):
    """(status, detail): FINISHED أو ERROR أو ("", آخر حالة).

    /media_publish قبل ما الحاوية تبقى FINISHED بيرجع 400 «Media not found or
    unavailable»، وده اللي كان بيتسجل publish_failed من غير سبب واضح.
    """
    last = ""
    for _ in range(tries):
        try:
            r = http.get(graph + "/" + str(creation_id),
                         params={"fields": "status_code,status",
                                 "access_token": token}, timeout=30)
            data = r.json() if getattr(r, "ok", True) else {}
        except Exception as e:  # noqa: BLE001 - الحالة بتتقرر من اللي بعدها
            data, last = {}, repr(e)[:120]
            time.sleep(poll_seconds)
            continue
        code = str((data or {}).get("status_code") or "")
        if code == "FINISHED":
            return "FINISHED", ""
        if code == "ERROR":
            return "ERROR", str((data or {}).get("status") or "")[:300]
        if code:
            last = code
        time.sleep(poll_seconds)
    return "", last


def publish_photo(job, image_path, cfg=None, http=requests, log=print,
                  host=None, poll_seconds=3.0):
    """(معرّف الميديا أو None، سبب الفشل أو "").

    بيرفع الصورة على فرع الشرائح، وبعدها ينشئ حاوية ويستنى FINISHED وينشر.
    الفشل بيرجع سبب مكتوب وبيتسجل في upload_errors.
    """
    cfg = config.CFG if cfg is None else cfg
    ig_user_id, why = instagram.resolve_ig_user_id(cfg, http=http, log=log)
    ig_token = config.page_token(cfg)
    if not ig_user_id or not ig_token:
        reason = "no_account: %s" % (why or "بيانات الحساب غير موجودة")
        log("❌ إنستجرام: %s" % reason)
        log_upload_error("instagram_photo", job, None, "no_account", reason)
        return None, reason

    # 1. رابط عام من فرع الشرائح (نفس مسار الكاروسيل، من غير استضافة خارجية)
    try:
        if host is None:
            from autovideo.carousel import host as slides_host
            host = slides_host.commit_slides
        urls, rep = host([image_path], subdir="quotes")
        public_url = str((urls or [""])[0] or "").strip()
    except Exception as e:  # noqa: BLE001 - الفشل بيتقرر ويتسجل مش بيطلع
        public_url = ""
        rep = {"error": repr(e)[:200]}
    if not public_url:
        reason = "no_public_url: %s" % ((rep or {}).get("error") or "مفيش رابط")
        log("❌ إنستجرام: %s" % reason)
        log_upload_error("instagram_photo", job, None, "no_public_url", reason)
        return None, reason

    graph = _graph(cfg)
    try:
        created = http.post(graph + "/" + str(ig_user_id) + "/media",
                            data={"image_url": public_url,
                                  "caption": _caption(job),
                                  "access_token": ig_token},
                            timeout=60)
    except Exception as e:  # noqa: BLE001
        reason = "exception: %s" % type(e).__name__
        log("❌ إنستجرام: %s — %s" % (reason, str(e)[:160]))
        log_upload_error("instagram_photo", job, None, reason, str(e)[:600])
        return None, reason

    if getattr(created, "status_code", 0) not in (200, 201):
        reason = "container_failed: HTTP %s" % getattr(created, "status_code", "?")
        log("❌ إنستجرام: %s — %s" % (reason, str(getattr(created, "text", ""))[:200]))
        log_upload_error("instagram_photo", job, getattr(created, "status_code", None),
                         "container_failed", str(getattr(created, "text", ""))[:400])
        return None, reason

    try:
        creation_id = str((created.json() or {}).get("id") or "")
    except Exception:  # noqa: BLE001
        creation_id = ""
    if not creation_id:
        reason = "no_media_id"
        log("❌ إنستجرام: %s" % reason)
        log_upload_error("instagram_photo", job, None, "no_media_id",
                         "رد إنشاء الحاوية من غير id")
        return None, reason

    # 2. استنى الحاوية تبقى جاهزة قبل النشر (بدل ما ننشر ونجمع 400 غامض).
    status, detail = _wait_container(graph, creation_id, ig_token, http=http,
                                     log=log, poll_seconds=poll_seconds)
    if status == "ERROR":
        reason = "container_error: %s" % (detail or "?")
        log("❌ إنستجرام: %s" % reason)
        log_upload_error("instagram_photo", job, None, "container_error", (detail or "")[:400])
        return None, reason

    # 3. النشر. لو الصورة لسه بتتجهز، إنستجرام بيرفض بكود «الوسائط غير جاهزة»،
    #    فبنعيد المحاولة بدل ما نعتبرها فشل نهائي.
    last = ""
    for _ in range(3):
        try:
            pub = http.post(graph + "/" + str(ig_user_id) + "/media_publish",
                            data={"creation_id": creation_id,
                                  "access_token": ig_token},
                            timeout=60)
        except Exception as e:  # noqa: BLE001
            last = "exception: %s" % type(e).__name__
            time.sleep(poll_seconds)
            continue
        if getattr(pub, "status_code", 0) in (200, 201):
            try:
                media_id = str((pub.json() or {}).get("id") or "")
            except Exception:  # noqa: BLE001
                media_id = ""
            if media_id:
                log("✅ إنستجرام: %s" % media_id)
                return media_id, ""
            last = "no_media_id"
        else:
            last = "publish_failed: HTTP %s — %s" % (
                getattr(pub, "status_code", "?"),
                str(getattr(pub, "text", ""))[:200])
        time.sleep(poll_seconds)

    log("❌ إنستجرام: %s" % last)
    log_upload_error("instagram_photo", job, None, last.split(":")[0], last)
    return None, last
