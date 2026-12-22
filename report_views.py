#!/usr/bin/env python3
"""تقرير مشاهدات يوتيوب من history.json.

بيشتغل من جذر المشروع:

    python report_views.py

بيقرأ معرّفات الفيديو من history.json، بيجيبها من يوتيوب ٥٠ في المرة،
وبيكتب views_report.md ويطبعه. بيستخدم نفس توكن القناة اللي بيرفع بيه.
لو التوكن مش فيه صلاحية youtube.readonly بيوقف برسالة واضحة، مش بيكمل
بتقرير فاضي.
"""
import json
import os
import sys

import requests

from autovideo import config
from autovideo.publish.youtube import yt_headers

API = "https://www.googleapis.com/youtube/v3/"
BATCH = 50
REPORT = "views_report.md"


def history_ids(path=None):
    """معرّفات يوتيوب من history.json، بدون تكرار وبترتيب أول ظهور."""
    path = path or os.path.join(config.BASE, "history.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        sys.exit("history.json مش مقروء (%s): %s" % (path, e))
    if not isinstance(data, list):
        sys.exit("history.json لازم يكون قائمة، اللي موجود: %s" % type(data).__name__)
    ids, seen = [], set()
    for rec in data:
        vid = (rec or {}).get("yt")
        if isinstance(vid, str) and vid.strip() and vid not in seen:
            seen.add(vid)
            ids.append(vid)
    return ids


def _fail(what, r):
    """يوقف برسالة واضحة: صلاحية ناقصة أو خطأ من يوتيوب."""
    body = {}
    try:
        body = r.json()
    except Exception:
        pass
    msg = ((body.get("error") or {}).get("message") or (r.text or "")[:200])
    if r.status_code in (401, 403):
        sys.exit("فشل %s: صلاحية youtube.readonly ناقصة أو التوكن مرفوض.\n"
                 "رسالة يوتيوب: %s\n"
                 "الحل: جدّد yt_refresh_token بصلاحيات youtube.readonly و youtube.upload."
                 % (what, msg))
    sys.exit("فشل %s: HTTP %s — %s" % (what, r.status_code, msg))


def fetch_videos(ids, headers, http=requests):
    """بيانات الفيديو (عنوان/تاريخ/إحصائيات) بالجملة، ٥٠ في الطلب."""
    items = []
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        r = http.get(API + "videos",
                     params={"part": "snippet,statistics", "id": ",".join(chunk)},
                     headers=headers, timeout=30)
        if r.status_code != 200:
            _fail("videos.list", r)
        items.extend((r.json() or {}).get("items") or [])
    return items


def fetch_channel(headers, http=requests):
    r = http.get(API + "channels",
                 params={"part": "statistics,snippet", "mine": "true"},
                 headers=headers, timeout=30)
    if r.status_code != 200:
        _fail("channels.list", r)
    items = (r.json() or {}).get("items") or []
    return items[0] if items else None


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _cell(text, width=60):
    return str(text or "").replace("|", "/").replace("\n", " ")[:width]


def build_report(items, ch):
    """نص التقرير العربي. items بترتيب النشر من الأحدث للأقدم."""
    rows = []
    total_views = total_likes = total_comments = 0
    for x in items:
        sn = x.get("snippet") or {}
        st = x.get("statistics") or {}
        views = _num(st.get("viewCount")) or 0
        likes = _num(st.get("likeCount")) or 0
        comments = _num(st.get("commentCount")) or 0
        total_views += views
        total_likes += likes
        total_comments += comments
        rows.append("| %s | %s | %s | %s | %s |"
                    % (_cell(sn.get("title")),
                       str(sn.get("publishedAt") or "")[:10],
                       views, likes, comments))
    out = ["# تقرير مشاهدات يوتيوب", ""]
    if ch:
        st = ch.get("statistics") or {}
        out.append("- القناة: %s" % _cell((ch.get("snippet") or {}).get("title"), 80))
        out.append("- المشتركون: %s" % (st.get("subscriberCount") or "غير متاح"))
        out.append("- إجمالي مشاهدات القناة: %s" % (st.get("viewCount") or "غير متاح"))
    out.append("- عدد الفيديوهات في التقرير: %d" % len(items))
    out += ["", "| الفيديو | تاريخ النشر | مشاهدات | إعجابات | تعليقات |",
            "| --- | --- | --- | --- | --- |"]
    out += rows
    out += ["", "- إجمالي مشاهدات الفيديوهات دي: %d" % total_views,
            "- إجمالي الإعجابات: %d" % total_likes,
            "- إجمالي التعليقات: %d" % total_comments]
    if not items:
        out.append("")
        out.append("مفيش فيديوهات منشورة على يوتيوب في history.json لحد الآن.")
    return "\n".join(out) + "\n"


def main(argv=None, http=requests, base=None, headers=None):
    base = base or config.BASE
    ids = history_ids(os.path.join(base, "history.json"))
    if not ids:
        print("مفيش فيديوهات يوتيوب في history.json — مفيش تقرير.")
        return 0
    try:
        headers = headers or yt_headers()
    except KeyError as e:
        sys.exit("config.json ناقص مفتاح يوتيوب: %s" % e)
    except Exception as e:
        sys.exit("تعذر تجديد توكن يوتيوب: %r" % (e,))
    items = fetch_videos(ids, headers, http)
    items.sort(key=lambda x: (x.get("snippet") or {}).get("publishedAt") or "", reverse=True)
    ch = fetch_channel(headers, http)
    text = build_report(items, ch)
    path = os.path.join(base, REPORT)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("اتكتب في: %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
