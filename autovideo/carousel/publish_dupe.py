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


def _cairo_hour(created):
    """ساعة القاهرة من created_time بتاع Graph (UTC)."""
    from datetime import datetime, timezone
    s = str(created or "").strip()
    try:
        s2 = s.replace("Z", "+00:00")
        if len(s2) >= 5 and s2[-5] in "+-" and s2[-3] != ":":
            s2 = s2[:-2] + ":" + s2[-2:]
        dt = datetime.fromisoformat(s2)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        try:
            from zoneinfo import ZoneInfo
            return dt.astimezone(ZoneInfo("Africa/Cairo")).hour
        except Exception:
            return dt.hour
    except Exception:
        return None


def find_today_carousel(posts, today=None, photos=4, marker=None, base=None,
                        hour=None):
    """بوست كاروسيل بتاريخ اليوم (UTC) لو موجود - عشان مفيش نشر مكرر.

    marker: علامة السلوت بالساعة (#أذكار_17). base + hour: علامة النوع
    القديمة (#أذكار) لنفس الساعة - البوستات اللي اتنشرت قبل ما نضيف الساعة
    للعلامة لسه بتمنع التكرار في نفس السلوت.
    """
    from datetime import datetime, timezone
    today = today or datetime.now(timezone.utc).date()
    for p in posts or []:
        created = str((p or {}).get("created_time") or "")
        try:
            day = datetime.strptime(created[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day != today or not is_carousel_post(p, photos=photos):
            continue
        msg = str((p or {}).get("message") or "")
        if marker and marker in msg:
            return p
        if base and base in msg and hour is not None and _cairo_hour(created) == hour:
            return p
        if not marker and not base:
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
