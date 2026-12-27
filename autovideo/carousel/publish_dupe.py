"""حارس التكرار قبل نشر الكاروسيل: مفيش كاروسيل تاني في نفس اليوم.

ليه ملف منفصل: نشر بوست مكرر على صفحة حقيقية غلط مش رجعي بسهولة، فالمنطق ده
لازم يتنفّذ قبل أي نشر، ويبقى ليه تستاته المستقلة.
"""
import requests

from autovideo import config
from autovideo.carousel.publish import GRAPH, _error_fields, _page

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
                     params={"fields": "id,created_time,permalink_url,message,attachments",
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


def find_today_carousel(posts, today=None, photos=4, marker=None):
    """بوست كاروسيل بتاريخ اليوم (UTC) لو موجود - عشان مفيش نشر مكرر.

    marker: لو موجود، البوست لازم يكون فيه العلامة دي في نصه، عشان الحارس
    يبقى لكل نوع (أذكار / آية) مش لكل يوم.
    """
    from datetime import datetime, timezone
    today = today or datetime.now(timezone.utc).date()
    for p in posts or []:
        created = str((p or {}).get("created_time") or "")
        try:
            day = datetime.strptime(created[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day == today and is_carousel_post(p, photos=photos):
            if marker and marker not in str((p or {}).get("message") or ""):
                continue
            return p
    return None




def delete_post(post_id, cfg=None, http=requests, log=print):
    """يمسح بوست واحد بالـid. بيرجع {ok, status, error}."""
    page_id, token = _page(cfg)
    report = {"ok": False, "status": None, "error": None, "post_id": post_id}
    if not page_id or not token:
        report["error"] = "بيانات صفحة فيسبوك ناقصة"
        log("CAROUSEL PUBLISH: %s" % report["error"])
        return report
    if not post_id:
        report["error"] = "مفيش post id للمسح"
        return report
    try:
        r = http.delete(GRAPH + "/" + str(post_id), params={"access_token": token},
                        timeout=60)
        data = r.json() if hasattr(r, "json") else {}
    except Exception as e:
        report["error"] = {"message": repr(e)[:300]}
        log("CAROUSEL PUBLISH: فشل مسح %s - %r" % (post_id, e))
        return report
    report["status"] = getattr(r, "status_code", None)
    if report["status"] and report["status"] >= 400:
        report["error"] = _error_fields(data) or {"message": str(data)[:200]}
        log("CAROUSEL PUBLISH: فشل مسح %s - %s" % (post_id, report["error"]))
        return report
    report["ok"] = True
    log("CAROUSEL PUBLISH: اتمسح البوست %s" % post_id)
    return report
