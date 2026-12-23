#!/usr/bin/env python3
"""تقرير مشاهدات يوتيوب.

بيشتغل من جذر المشروع (أو من أي مكان):

    python -m autovideo.legacy.report_views            # كل الفيديوهات
    python -m autovideo.legacy.report_views --history   # اللي في history.json

الافتراضي بيقرأ قائمة الرفع (uploads playlist) بتاعة القناة، فبيغطي حتى
الفيديوهات اللي اترفعت قبل ما المشروع يبقى تحت إيدينا. بيجيب الإحصائيات
٥٠ فيديو في الطلب، وبيقرأ تاريخ.json بس عشان يكتب موضوع كل فيديو جنب أرقامه.

بيستخدم نفس توكن القناة اللي بيرفع بيه. لو التوكن مش فيه صلاحية
youtube.readonly بيوقف برسالة واضحة، مش بيكتب تقرير فاضي.
"""
import json
import os
import sys

import requests

from autovideo import config
from autovideo.publish.youtube import yt_headers

API = "https://www.googleapis.com/youtube/v3/"
BATCH = 50          # أقصى عدد معرّفات في videos.list
PAGE = 50           # أقصى عدد عناصر في صفحة playlistItems
REPORT = "views_report.md"


def history_map(path=None):
    """{معرّف الفيديو: الموضوع} من history.json."""
    path = path or os.path.join(config.BASE, "history.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        sys.exit("history.json مش مقروء (%s): %s" % (path, e))
    if not isinstance(data, list):
        sys.exit("history.json لازم يكون قائمة، اللي موجود: %s" % type(data).__name__)
    out = {}
    for rec in data:
        vid = (rec or {}).get("yt")
        if isinstance(vid, str) and vid.strip():
            out.setdefault(vid, (rec.get("topic") or "").strip())
    return out


def history_ids(path=None):
    """معرّفات يوتيوب من history.json، بدون تكرار وبترتيب أول ظهور."""
    return list(history_map(path))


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


def fetch_channel(headers, http=requests):
    """بيانات القناة + قائمة الرفع بتاعتها."""
    r = http.get(API + "channels",
                 params={"part": "statistics,snippet,contentDetails", "mine": "true"},
                 headers=headers, timeout=30)
    if r.status_code != 200:
        _fail("channels.list", r)
    items = (r.json() or {}).get("items") or []
    return items[0] if items else None


def uploads_playlist(ch):
    """معرّف قائمة الرفع من بيانات القناة، أو None."""
    try:
        return ch["contentDetails"]["relatedPlaylists"]["uploads"]
    except (KeyError, TypeError):
        return None


def fetch_upload_ids(playlist_id, headers, http=requests, max_pages=40):
    """كل معرّفات الفيديوهات في قائمة الرفع، بصفحات ٥٠."""
    ids, token = [], None
    for _ in range(max_pages):
        params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": PAGE}
        if token:
            params["pageToken"] = token
        r = http.get(API + "playlistItems", params=params, headers=headers, timeout=30)
        if r.status_code != 200:
            _fail("playlistItems", r)
        body = r.json() or {}
        for item in body.get("items") or []:
            vid = ((item.get("contentDetails") or {}).get("videoId"))
            if vid:
                ids.append(vid)
        token = body.get("nextPageToken")
        if not token:
            break
    return ids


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


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _cell(text, width=60):
    return str(text or "").replace("|", "/").replace("\n", " ")[:width]


def build_report(items, ch, topics=None, source=""):
    """نص التقرير العربي. items بترتيب النشر من الأحدث للأقدم."""
    topics = topics or {}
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
        rows.append("| %s | %s | %s | %s | %s | %s |"
                    % (_cell(sn.get("title")),
                       _cell(topics.get(x.get("id"), ""), 40),
                       str(sn.get("publishedAt") or "")[:10],
                       views, likes, comments))
    out = ["# تقرير مشاهدات يوتيوب", ""]
    if ch:
        st = ch.get("statistics") or {}
        out.append("- القناة: %s" % _cell((ch.get("snippet") or {}).get("title"), 80))
        out.append("- المشتركون: %s" % (st.get("subscriberCount") or "غير متاح"))
        out.append("- إجمالي مشاهدات القناة: %s" % (st.get("viewCount") or "غير متاح"))
    out.append("- المصدر: %s" % (source or "history.json"))
    out.append("- عدد الفيديوهات في التقرير: %d" % len(items))
    out += ["", "| الفيديو | الموضوع | تاريخ النشر | مشاهدات | إعجابات | تعليقات |",
            "| --- | --- | --- | --- | --- | --- |"]
    out += rows
    out += ["", "- إجمالي مشاهدات الفيديوهات دي: %d" % total_views,
            "- إجمالي الإعجابات: %d" % total_likes,
            "- إجمالي التعليقات: %d" % total_comments]
    if not items:
        out += ["", "مفيش فيديوهات في التقرير."]
    return "\n".join(out) + "\n"


def main(argv=None, http=requests, base=None, headers=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    base = base or config.BASE
    only_history = "--history" in argv
    topics = history_map(os.path.join(base, "history.json"))
    try:
        headers = headers or yt_headers()
    except KeyError as e:
        sys.exit("config.json ناقص مفتاح يوتيوب: %s" % e)
    except Exception as e:
        sys.exit("تعذر تجديد توكن يوتيوب: %r" % (e,))

    ch = fetch_channel(headers, http)
    if only_history:
        ids = list(topics)
        source = "history.json"
    else:
        playlist = uploads_playlist(ch)
        if not playlist:
            sys.exit("مش لاقي قائمة الرفع بتاعة القناة؛ جرّب: python -m autovideo.legacy.report_views --history")
        ids = fetch_upload_ids(playlist, headers, http)
        source = "قائمة الرفع بتاعة القناة"
    if not ids:
        print("مفيش فيديوهات (%s) — مفيش تقرير." % source)
        return 0

    items = fetch_videos(ids, headers, http)
    items.sort(key=lambda x: (x.get("snippet") or {}).get("publishedAt") or "", reverse=True)
    text = build_report(items, ch, topics, source)
    path = os.path.join(base, REPORT)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print("اتكتب في: %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
