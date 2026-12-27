"""نشر الكاروسيل: ألبوم صور على فيسبوك، وكاروسيل إنستجرام.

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
        pid = str(data["id"])
        if "_" in pid:
            page, post = pid.split("_", 1)
            report["permalink"] = "https://www.facebook.com/%s/posts/%s" % (page, post)
        else:
            report["permalink"] = "https://www.facebook.com/" + pid
        report["ok"] = True
        log("CAROUSEL PUBLISH: ألبوم فيسبوك %s (%d صورة)"
            % (report["post_id"], len(report["photo_ids"])))
    except Exception as e:
        report["error"] = {"message": repr(e)[:300]}
        log("CAROUSEL PUBLISH: فشل إنشاء البوست - %r" % (e,))
    return report


def recent_posts(cfg=None, http=requests, limit=5, log=print):
    """آخر بوستات الصفحة على فيسبوك - للتحقق من التكرار قبل النشر.

    التقرير: {ok, posts, error}. فشل القراءة مش فشل نشر: اللي بينشر بيقرر
    لوحده، بس بيسجّل السبب.
    """
    page_id, token = _page(cfg)
    report = {"ok": False, "posts": [], "error": None}
    if not page_id or not token:
        report["error"] = "بيانات صفحة فيسبوك ناقصة (fb_page_id/fb_page_token)"
        log("CAROUSEL PUBLISH: %s" % report["error"])
        return report
    try:
        r = http.get(GRAPH + "/" + page_id + "/posts",
                     params={"fields": "id,created_time,permalink_url,attachments",
                             "limit": int(limit), "access_token": token},
                     timeout=60)
        data = r.json() if hasattr(r, "json") else {}
    except Exception as e:
        report["error"] = {"message": repr(e)[:300]}
        log("CAROUSEL PUBLISH: فشل قراءة بوستات الصفحة - %r" % (e,))
        return report
    if getattr(r, "status_code", 0) >= 400:
        report["error"] = _error_fields(data)
        log("CAROUSEL PUBLISH: فشل قراءة بوستات الصفحة - %s" % report["error"])
        return report
    report["posts"] = list((data or {}).get("data") or [])
    report["ok"] = True
    return report


def is_carousel_post(post, photos=4):
    """بوست كاروسيل؟ (ألبوم أو مرفق فيه صور بعدد الشرائح)"""
    atts = ((post or {}).get("attachments") or {}).get("data") or []
    for a in atts:
        if str(a.get("type") or "").lower() == "album":
            return True
        sub = ((a.get("subattachments") or {}).get("data")) or []
        if len(sub) >= int(photos):
            return True
    return False


def find_today_carousel(posts, today=None, photos=4):
    """بوست كاروسيل بتاريخ اليوم (UTC) لو موجود - عشان مفيش نشر مكرر."""
    from datetime import datetime, timezone
    today = today or datetime.now(timezone.utc).date()
    for p in posts or []:
        created = str((p or {}).get("created_time") or "")
        try:
            day = datetime.strptime(created[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day == today and is_carousel_post(p, photos=photos):
            return p
    return None


def instagram_carousel(job, image_paths, cfg=None, http=requests, log=print, dry_run=True,
                       urls=None, caption=None, sleep=None, max_polls=20,
                       poll_seconds=3.0):
    """ينشر صور الكاروسيل كبوست كاروسيل واحد على إنستجرام.

    إنستجرام بيسحب الصور من **روابط عامة** مش من ملفات، فالمسار:
    كل رابط → item container بـis_carousel_item=true، وبعدين container أب
    بـmedia_type=CAROUSEL وchildren، وبعدها media_publish.

    التقرير: {ok, dry_run, container_ids, creation_id, media_id, permalink, error, files}.
    """
    if sleep is None:
        import time as _time
        sleep = _time.sleep
    cfg = config.CFG if cfg is None else cfg
    paths = [p for p in (image_paths or []) if p]
    links = [str(u).strip() for u in (urls or [])]
    report = {"ok": False, "dry_run": bool(dry_run), "container_ids": [],
              "creation_id": None, "media_id": None, "permalink": None,
              "error": None, "files": [os.path.basename(p) for p in paths]}
    if len(paths) < 2:
        report["error"] = "كاروسيل إنستجرام محتاج صورتين على الأقل (%d موجودة)" % len(paths)
        log("IG CAROUSEL: %s" % report["error"])
        return report
    if len(paths) > MAX_PHOTOS:
        report["error"] = "أكتر من %d صورة" % MAX_PHOTOS
        log("IG CAROUSEL: %s" % report["error"])
        return report
    if len(links) != len(paths):
        report["error"] = ("لازم رابط عام لكل صورة: %d صورة و%d رابط. "
                           "إنستجرام بيسحب من URL مش من ملف." % (len(paths), len(links)))
        log("IG CAROUSEL: %s" % report["error"])
        return report
    text = str(caption or (job or {}).get("quote_text")
               or (job or {}).get("title") or "").strip()
    if dry_run:
        report["ok"] = True
        log("IG CAROUSEL dry-run: %d صورة كانت هتتنشر كاروسيل واحد" % len(paths))
        return report
    ig_id = str(cfg.get("ig_user_id") or cfg.get("ig_business_id") or "").strip()
    token = str(config.page_token(cfg) or "").strip()
    if not ig_id or not token:
        report["error"] = "بيانات إنستجرام ناقصة (ig_user_id + توكن الصفحة)"
        log("IG CAROUSEL: %s" % report["error"])
        return report

    def _call(path, data, what):
        """نداء Graph واحد؛ بيرجع (data, error)."""
        try:
            r = http.post(GRAPH + "/" + path, data=data, timeout=120)
            body = r.json() if hasattr(r, "json") else {}
        except Exception as e:
            return None, {"message": repr(e)[:300], "step": what}
        if getattr(r, "status_code", 0) >= 400:
            err = _error_fields(body)
            err["step"] = what
            err["http_status"] = getattr(r, "status_code", None)
            return None, err
        return body, None

    # ١) container لكل صورة
    for url in links:
        body, err = _call(ig_id + "/media",
                          {"image_url": url, "is_carousel_item": "true",
                           "access_token": token}, "item_container")
        if err or not (body or {}).get("id"):
            report["error"] = err or {"message": "مفيش id للـitem container", "step": "item_container"}
            log("IG CAROUSEL: فشل item container - %s" % report["error"])
            return report
        report["container_ids"].append(body["id"])

    # ٢) نستنى كل container يخلص معالجة (FINISHED) قبل الأب
    for cid in report["container_ids"]:
        for _ in range(max(1, int(max_polls))):
            try:
                r = http.get(GRAPH + "/" + cid,
                             params={"fields": "status_code", "access_token": token},
                             timeout=60)
                data = r.json() if hasattr(r, "json") else {}
            except Exception as e:
                report["error"] = {"message": repr(e)[:300], "step": "poll"}
                log("IG CAROUSEL: فشل قراءة حالة %s - %r" % (cid, e))
                return report
            status = str((data or {}).get("status_code") or "").upper()
            if status == "FINISHED":
                break
            if status in ("ERROR", "EXPIRED"):
                report["error"] = {"message": "container %s حالته %s" % (cid, status),
                                   "step": "poll"}
                log("IG CAROUSEL: %s" % report["error"])
                return report
            sleep(poll_seconds)
        else:
            report["error"] = {"message": "container %s مخلصش معالجة في الوقت" % cid,
                               "step": "poll"}
            log("IG CAROUSEL: %s" % report["error"])
            return report

    # ٣) container الأب
    body, err = _call(ig_id + "/media",
                      {"media_type": "CAROUSEL",
                       "children": ",".join(report["container_ids"]),
                       "caption": text, "access_token": token}, "carousel_container")
    if err or not (body or {}).get("id"):
        report["error"] = err or {"message": "مفيش id للـcarousel container",
                                  "step": "carousel_container"}
        log("IG CAROUSEL: فشل container الأب - %s" % report["error"])
        return report
    report["creation_id"] = body["id"]

    # ٤) النشر
    body, err = _call(ig_id + "/media_publish",
                      {"creation_id": report["creation_id"], "access_token": token},
                      "media_publish")
    if err or not (body or {}).get("id"):
        report["error"] = err or {"message": "مفيش media id بعد النشر", "step": "media_publish"}
        log("IG CAROUSEL: فشل النشر - %s" % report["error"])
        return report
    report["media_id"] = body["id"]
    report["ok"] = True
    log("IG CAROUSEL: اتنشر %s (%d صورة)" % (report["media_id"], len(report["container_ids"])))

    # ٥) اللينك (اختياري، مش شرط للنجاح)
    try:
        r = http.get(GRAPH + "/" + report["media_id"],
                     params={"fields": "permalink", "access_token": token}, timeout=60)
        data = r.json() if hasattr(r, "json") else {}
        report["permalink"] = (data or {}).get("permalink")
    except Exception:
        report["permalink"] = None
    return report


def instagram_probe(cfg=None, http=requests, log=print):
    """فحص قراءة فقط لقدرة إنستجرام: هل الصفحة مربوطة بحساب، وهل التوكن شايفه.

    مابيكتبش ولا بينشر أي حاجة. بيرجع {page_id, linked_ig, token_sees, errors}.
    الغرض: نعرف الناقص بالظبط (ربط الحساب / صلاحية النشر) من غير Graph Explorer.
    """
    cfg = config.CFG if cfg is None else (cfg or {})
    page_id = str(config.page_id(cfg) or "").strip()
    token = str(config.page_token(cfg) or "").strip()
    out = {"page_id": page_id, "linked_ig": "", "token_sees": "",
           "pinned_ig": "", "errors": []}
    if not page_id or not token:
        out["errors"].append("مفيش page_id أو توكن صفحة في الإعدادات")
        log("IG PROBE: %s" % out["errors"][-1])
        return out
    graph = "https://graph.facebook.com/" + config.ig_api_version(cfg)
    try:
        r = http.get(graph + "/" + page_id,
                     params={"fields": "instagram_business_account,username",
                             "access_token": token}, timeout=20)
        data = r.json() if hasattr(r, "json") else {}
        if getattr(r, "status_code", 0) >= 400:
            out["errors"].append("page lookup: %s" % (_error_fields(data),))
        else:
            out["linked_ig"] = str((data.get("instagram_business_account") or {}).get("id") or "")
            out["page_username"] = str(data.get("username") or "")
    except Exception as e:
        out["errors"].append("page lookup failed: %r" % (e,))
    pinned = str(config.ig_user_id(cfg) or "").strip()
    target = out["linked_ig"] or pinned
    out["pinned_ig"] = pinned
    if target:
        try:
            r = http.get(graph + "/" + target,
                         params={"fields": "username,followers_count",
                                 "access_token": token}, timeout=20)
            data = r.json() if hasattr(r, "json") else {}
            if getattr(r, "status_code", 0) >= 400:
                out["errors"].append("ig lookup: %s" % (_error_fields(data),))
            else:
                out["token_sees"] = str(data.get("username") or "")
                out["followers"] = data.get("followers_count")
        except Exception as e:
            out["errors"].append("ig lookup failed: %r" % (e,))
    log("IG PROBE: page=%s linked_ig=%s pinned=%s token_sees=%s errors=%s"
        % (out["page_id"], out["linked_ig"] or "-", out["pinned_ig"] or "-",
           out["token_sees"] or "-", out["errors"] or "-"))
    return out


def _cairo_day(stamp):
    """تاريخ القاهرة من timestamp بتاع Graph (UTC) - عشان اليوم يتحسب صح."""
    s = str(stamp or "").strip()
    try:
        from datetime import datetime, timezone
        s2 = s.replace("Z", "+00:00")
        if len(s2) >= 5 and s2[-5] in "+-" and s2[-3] != ":":
            s2 = s2[:-2] + ":" + s2[-2:]
        dt = datetime.fromisoformat(s2)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            from zoneinfo import ZoneInfo
            return dt.astimezone(ZoneInfo("Africa/Cairo")).date().isoformat()
        except Exception:
            return dt.date().isoformat()
    except Exception:
        return s[:10]


def instagram_find_today(cfg=None, marker="", date=None, log=print,
                         http=requests, limit=25, base="", hour=None):
    """حارس إنستجرام المستقل: بوست النهاردة اللي فيه الماركر، لو موجود.

    الحارس بتاع فيسبوك بيرجع "منشور بالفعل" قبل ما نوصل لإنستجرام، فلو
    اعتمدنا عليه بس، إعادة تشغيل النهاردة عمرها ما هتحاول إنستجرام تاني.
    ده بيسأل إنستجرام نفسه (Graph /media) فبيشتغل مهما كان حال فيسبوك.
    """
    cfg = config.CFG if cfg is None else cfg
    report = {"ok": False, "found": False, "id": None, "permalink": None,
              "timestamp": None, "checked": 0, "error": None}
    ig_id = str(config.ig_user_id(cfg) or "").strip()
    token = str(config.page_token(cfg) or "").strip()
    if not ig_id or not token:
        report["error"] = "بيانات إنستجرام ناقصة (ig_user_id + توكن الصفحة)"
        return report
    if date is None:
        date = _cairo_day(datetime_now_iso())
    try:
        r = http.get(GRAPH + "/" + ig_id + "/media",
                     params={"fields": "id,caption,timestamp,permalink",
                             "limit": int(limit), "access_token": token},
                     timeout=60)
        body = r.json() if hasattr(r, "json") else {}
    except Exception as e:
        report["error"] = repr(e)[:200]
        return report
    if getattr(r, "status_code", 0) >= 400:
        report["error"] = _error_fields(body)
        return report
    rows = body.get("data") or []
    report["ok"] = True
    report["checked"] = len(rows)
    for row in rows:
        cap = str((row or {}).get("caption") or "")
        if _cairo_day((row or {}).get("timestamp")) != date:
            continue
        ok_mark = bool(marker) and marker in cap
        if not ok_mark and base and base in cap and hour is not None:
            # بوست قديم بعلامة النوع بس: بنقبله لو ساعة القاهرة بتاعته هي ساعة السلوت
            stamp = str((row or {}).get("timestamp") or "")
            try:
                from datetime import datetime, timezone
                s2 = stamp.replace("Z", "+00:00")
                if len(s2) >= 5 and s2[-5] in "+-" and s2[-3] != ":":
                    s2 = s2[:-2] + ":" + s2[-2:]
                dt = datetime.fromisoformat(s2)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                try:
                    from zoneinfo import ZoneInfo
                    dt = dt.astimezone(ZoneInfo("Africa/Cairo"))
                except Exception:
                    pass
                ok_mark = int(dt.hour) == int(hour)
            except Exception:
                ok_mark = False
        if not ok_mark:
            continue
        report.update({"found": True, "id": str(row.get("id") or ""),
                       "permalink": row.get("permalink"),
                       "timestamp": row.get("timestamp")})
        log("IG GUARD: بوست النهاردة موجود بالفعل - %s" % report["id"])
        return report
    log("IG GUARD: مفيش بوست إنستجرام النهاردة (%d بوست اتفحص)" % len(rows))
    return report


def datetime_now_iso():
    """الوقت الحالي UTC بشكل ISO - منفصل عشان الاختبارات تقدر تتحكم فيه."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
