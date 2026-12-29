"""قوائم التشغيل على يوتيوب: كل فيديو بيتسجّل في قائمة عائلته.

ليه: قائمة التشغيل أرخص طريقة تزوّد وقت المشاهدة على القناة. يوتيوب بيقترح
الفيديو اللي بعده من نفس القائمة، والمشاهد بيكمّل من غير ما يبحث. الفيديو
دلوقتي بيروح للقناة ومحدش بيلمّه في قائمة، فالمشاهدة بتخلص عند آخر الفيديو.

الملف ده best-effort بالكامل، زي الغلاف: أي فشل (كوتا، صلاحية، شبكة) بيرجع
نتيجة فيها ok=False وسبب، وعمره ما بيرمي استثناء للـcaller، وعمره ما بيوقف
نشر. الرفع نجح قبل ما نوصل هنا، والقائمة زيادة مش نقص.

قاعدة الكتابة: بنكتب بس لما نبقى عارفين. لو قراءة يوتيوب فشلت (كوتا، شبكة،
صلاحية) مش بننشئ قائمة ومش بنضيف فيديو، لأن الكتابة على شك بتعمل قوائم أو
إضافات مكررة محدش بيعرف ينضفها.

المفتاح `playlist_filing` في config.json (افتراضي True) عشان نقفلها من غير
كود لو يوتيوب رفض أو القايمة بقت ضوضاء.
"""

API = "https://www.googleapis.com/youtube/v3"

# العائلة من مفتاح السلوت: "adhkar@05:30" -> "adhkar". الأسماء اللي تحت هي
# اللي بتظهر للمشاهد، فبتتكتب عربي فصيح من غير هاشتاجات.
PLAYLIST_NAMES = {
    "story": "حكايات النور",
    "stories": "حكايات النور",
    "adhkar": "أذكار المسلم",
    "quran": "تلاوات وخواطر قرآنية",
    "quotes": "حِكَم وأقوال",
    "video": "قصص ومعلومات إسلامية",
}
DEFAULT_NAME = PLAYLIST_NAMES["video"]

MAX_PAGES = 3          # ٣ صفحات × ٥٠ = ١٥٠ قائمة: أكتر من كده مش واقعي
PAGE = 50


class LookupFailed(Exception):
    """قراءة يوتيوب فشلت، فمش معروف إن القائمة/الفيديو موجود ولا لأ.

    الفرق مهم: «مش موجودة» معناها اكتب (أنشئ/أضف)، و«مش عارف» معناها ما
    تكتبش. الكتابة على شك بتعمل قوائم مكررة أو إضافة مكررة، ومحدش بيعرف
    ينضفها بعد كده.
    """


def family(kind):
    """عائلة المحتوى من مفتاح السلوت: "adhkar@05:30" -> "adhkar"."""
    return str(kind or "").split("@")[0].strip().lower()


def playlist_name(kind):
    """اسم القائمة اللي الفيديو ده بيتسجّل فيها."""
    return PLAYLIST_NAMES.get(family(kind), DEFAULT_NAME)


def enabled(cfg=None):
    """القفل من الإعداد. الغياب = مفعّلة (زي باقي مفاتيح المشروع)."""
    if cfg is None:
        from autovideo import config
        cfg = config.CFG
    try:
        return bool((cfg or {}).get("playlist_filing", True))
    except Exception:
        return True


def _http(http):
    if http is not None:
        return http
    import requests
    return requests


def find_playlist(name, headers, http=None, log=print):
    """معرّف قائمة بالاسم ده، أو None لو القراءة نجحت والقائمة مش موجودة.

    بيرمي LookupFailed لو القراءة نفسها فشلت: ساعتها مش عارفين حاجة.
    """
    http = _http(http)
    token = None
    for _ in range(MAX_PAGES):
        params = {"part": "snippet", "mine": "true", "maxResults": PAGE}
        if token:
            params["pageToken"] = token
        r = http.get(API + "/playlists", params=params, headers=headers, timeout=30)
        if r.status_code != 200:
            raise LookupFailed("playlists.list HTTP %s" % r.status_code)
        data = r.json() or {}
        for it in data.get("items") or []:
            if str((it.get("snippet") or {}).get("title") or "").strip() == name:
                return it.get("id")
        token = data.get("nextPageToken")
        if not token:
            return None
    # خلصنا السقف ولسه فيه صفحات: مش معروف إن القائمة موجودة ولا لأ،
    # والإنشاء على الشك بيعمل قائمة مكررة على القناة.
    raise LookupFailed("playlists.list: still more pages after %d" % MAX_PAGES)


def create_playlist(name, headers, http=None, log=print):
    """قائمة عامة جديدة بالاسم ده، وبترجع معرّفها أو None."""
    http = _http(http)
    body = {"snippet": {"title": name},
            "status": {"privacyStatus": "public"}}
    r = http.post(API + "/playlists", params={"part": "snippet,status"},
                  headers=headers, json=body, timeout=30)
    if r.status_code not in (200, 201):
        log("playlists.insert HTTP %s %s" % (r.status_code, getattr(r, "text", "")[:120]))
        return None
    return (r.json() or {}).get("id")


def has_video(playlist_id, video_id, headers, http=None, log=print):
    """الفيديو موجود في القائمة خلاص؟ (يمنع التكرار لو التشغيل اتعاد)."""
    http = _http(http)
    r = http.get(API + "/playlistItems",
                 params={"part": "contentDetails", "playlistId": playlist_id,
                         "videoId": video_id, "maxResults": 1},
                 headers=headers, timeout=30)
    if r.status_code != 200:
        raise LookupFailed("playlistItems.list HTTP %s" % r.status_code)
    return bool((r.json() or {}).get("items"))


def add_video(playlist_id, video_id, headers, http=None, log=print):
    """يضيف الفيديو للقائمة. بيرجع True لو الإضافة نجحت أو كانت موجودة."""
    http = _http(http)
    try:
        if has_video(playlist_id, video_id, headers, http=http, log=log):
            log("already in playlist %s" % playlist_id)
            return True
    except LookupFailed as e:
        # مش عارفين الفيديو موجود ولا لأ: الإضافة ممكن تكرره، فمفيش كتابة
        log("playlist item check failed (%s) - not inserting" % e)
        return False
    body = {"snippet": {"playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
    r = http.post(API + "/playlistItems", params={"part": "snippet"},
                  headers=headers, json=body, timeout=30)
    if r.status_code in (200, 201):
        return True
    log("playlistItems.insert HTTP %s %s" % (r.status_code, getattr(r, "text", "")[:120]))
    return False


def file_video(job, video_id=None, headers=None, headers_fn=None, cfg=None,
               http=None, log=print):
    """يسجّل الفيديو في قائمة عائلته. بيرجع dict، وعمره ما بيرمي.

    النتيجة: {"ok": bool, "playlist_id": str|None, "name": str, "reason": str}
    """
    job = job or {}
    res = {"ok": False, "playlist_id": None,
           "name": playlist_name(job.get("kind")), "reason": ""}
    try:
        if not enabled(cfg):
            res["reason"] = "disabled"
            return res
        vid = str(video_id or job.get("video_id") or "").strip()
        if not vid:
            res["reason"] = "no_video_id"
            return res
        h = headers
        if not h:
            if headers_fn is None:
                from autovideo.publish.youtube import yt_headers
                headers_fn = yt_headers
            h = headers_fn(cfg) if cfg is not None else headers_fn()
        try:
            pid = find_playlist(res["name"], h, http=http, log=log)
        except LookupFailed as e:
            # مش عارفين القائمة موجودة ولا لأ: إنشاء قائمة على الشك بيعمل
            # نسخة مكررة على القناة، فبنقف هنا ونسيبها للتشغيل اللي بعده.
            res["reason"] = "list_failed: %s" % e
            log("playlist lookup failed (%s) - no write" % e)
            return res
        if not pid:
            pid = create_playlist(res["name"], h, http=http, log=log)
        if not pid:
            res["reason"] = "no_playlist"
            return res
        res["playlist_id"] = pid
        if not add_video(pid, vid, h, http=http, log=log):
            res["reason"] = "insert_failed"
            return res
        res["ok"] = True
        log("playlist: %s -> %s" % (vid, res["name"]))
        return res
    except Exception as e:                     # شبكة، JSON غريب، صلاحية: مفيش رمي
        res["reason"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        log("playlist filing skipped: %s" % res["reason"])
        return res
