"""نشر الكاروسيل: ألبوم صور على فيسبوك، وكاروسيل إنستجرام (لسه TODO).

قواعد:
- مفيش نشر غير لما dry_run=False صريح.
- كل خطأ بيتسجل بالكامل (كود/نوع/رسالة) وبيرجع في التقرير، مش سطر مبهم.
- فيسبوك الأول لأن التوكن شغال؛ إنستجرام محتاج صلاحية إضافية (instagram_content_publish)
  ومساره متعدد الصور أعقد، فمتسجل TODO واضح بدل ما يتعمل نص-نص.
"""
import os

import requests

from autovideo import config

GRAPH = "https://graph.facebook.com/v20.0"

# أقصى عدد صور في ألبوم/كاروسيل واحد (حد إنستجرام، وفيسبوك بيسمح بأكتر).
MAX_PHOTOS = 10


def _error_fields(data):
    """حقول الخطأ الكاملة من رد Graph."""
    err = (data or {}).get("error") or {}
    return {
        "code": err.get("code"),
        "error_type": err.get("type"),
        "message": err.get("message"),
        "subcode": err.get("error_subcode"),
        "user_msg": err.get("error_user_msg"),
    }


def _page(cfg):
    cfg = config.CFG if cfg is None else cfg
    return str(cfg.get("fb_page_id") or "").strip(), str(config.page_token(cfg) or "").strip()


def facebook_album(job, image_paths, cfg=None, http=requests, log=print, dry_run=True,
                   caption=None):
    """ينشر صور الكاروسيل كألبوم واحد على فيسبوك.

    الطريقة الرسمية: كل صورة تترفع unpublished (published=false) وترجع id، وبعدين
    بوست واحد على الصفحة بـattached_media. التقرير: {ok, dry_run, photo_ids,
    post_id, error, files}.
    """
    cfg = config.CFG if cfg is None else cfg
    paths = [p for p in (image_paths or []) if p and os.path.isfile(p)]
    report = {"ok": False, "dry_run": bool(dry_run), "photo_ids": [], "post_id": None,
              "error": None, "files": [os.path.basename(p) for p in paths]}
    if len(paths) < 2:
        report["error"] = "الكاروسيل محتاج صورتين على الأقل (%d موجودة)" % len(paths)
        log("CAROUSEL PUBLISH: %s" % report["error"])
        return report
    if len(paths) > MAX_PHOTOS:
        report["error"] = "أكتر من %d صورة" % MAX_PHOTOS
        log("CAROUSEL PUBLISH: %s" % report["error"])
        return report
    text = str(caption or (job or {}).get("quote_text")
               or (job or {}).get("title") or "").strip()
    if dry_run:
        report["ok"] = True
        log("CAROUSEL PUBLISH dry-run: %d صورة كانت هتترفع كألبوم واحد على فيسبوك"
            % len(paths))
        return report
    page_id, token = _page(cfg)
    if not page_id or not token:
        report["error"] = "بيانات صفحة فيسبوك ناقصة (fb_page_id/fb_page_token)"
        log("CAROUSEL PUBLISH: %s" % report["error"])
        return report
    for path in paths:
        try:
            with open(path, "rb") as fh:
                r = http.post(GRAPH + "/" + page_id + "/photos",
                              data={"published": "false", "access_token": token},
                              files={"source": (os.path.basename(path), fh, "image/jpeg")},
                              timeout=120)
            data = r.json() if hasattr(r, "json") else {}
            if getattr(r, "status_code", 0) >= 400 or not data.get("id"):
                report["error"] = _error_fields(data) or {"message": str(data)[:200]}
                log("CAROUSEL PUBLISH: فشل رفع %s - %s"
                    % (os.path.basename(path), report["error"]))
                return report
            report["photo_ids"].append(data["id"])
        except Exception as e:
            report["error"] = {"message": repr(e)[:300]}
            log("CAROUSEL PUBLISH: فشل رفع %s - %r" % (os.path.basename(path), e))
            return report
    body = {"access_token": token, "message": text}
    for i, pid in enumerate(report["photo_ids"]):
        body["attached_media[%d]" % i] = '{"media_fbid":"%s"}' % pid
    try:
        r = http.post(GRAPH + "/" + page_id + "/feed", data=body, timeout=120)
        data = r.json() if hasattr(r, "json") else {}
        if getattr(r, "status_code", 0) >= 400 or not data.get("id"):
            report["error"] = _error_fields(data) or {"message": str(data)[:200]}
            log("CAROUSEL PUBLISH: فشل إنشاء البوست - %s" % report["error"])
            return report
        report["post_id"] = data["id"]
        report["ok"] = True
        log("CAROUSEL PUBLISH: ألبوم فيسبوك %s (%d صورة)"
            % (report["post_id"], len(report["photo_ids"])))
    except Exception as e:
        report["error"] = {"message": repr(e)[:300]}
        log("CAROUSEL PUBLISH: فشل إنشاء البوست - %r" % (e,))
    return report


def instagram_carousel(job, image_paths, cfg=None, http=requests, log=print, dry_run=True):
    """كاروسيل إنستجرام - TODO معلن، مش نص تنفيذ.

    المسار محتاج: رفع كل صورة كـitem container بـis_carousel_item=true، وبعدين
    container أب بـmedia_type=CAROUSEL وchildren، وبعدها media_publish. وكمان
    صلاحية instagram_content_publish على التوكن، وروابط عامة للصور (إنستجرام
    بيسحب الصور من URL مش من ملف). لحد ما الصلاحية والاستضافة العامّة يتوفرّوا،
    الدالة دي بتسجل TODO وبترجع تقرير مش ناجح بدل ما تحاول نص محاولة.
    """
    log("CAROUSEL INSTAGRAM: TODO - محتاج instagram_content_publish + استضافة عامة "
        "للصور + مسار children/container. فيسبوك هو المنصة الشغالة دلوقتي.")
    return {"ok": False, "dry_run": bool(dry_run), "todo": "instagram carousel",
            "error": "not implemented yet"}
