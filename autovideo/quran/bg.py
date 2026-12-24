"""خلفيات فيديوهات القرآن: فيديوهات وصور مناظر طبيعية بس، من غير أشخاص."""
import base64
import json
import os
import random
import re

import requests

from autovideo import config

USED_FILE = os.path.join(config.BASE, "quran_used.json")

QUERIES = ["mountains landscape", "waterfall", "ocean waves", "forest trees",
           "clouds sky timelapse", "river valley", "sunset landscape", "desert dunes",
           "lake reflection", "rain leaves", "stars night sky", "green meadow flowers"]
BANNED = set("""people person man men woman women girl boy child children kid baby human face portrait model
couple family bride wedding dance dancing yoga hiker hiking tourist crowd swimmer swimming surfer fisherman
bikini hands body silhouette dog cat pig statue buddha temple church cross city street car road building""".split())
UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36"}

VISION_PROMPT = ("Is this a pure natural landscape with NO humans or human body parts, no animals as the main "
                 'subject, no buildings, no religious symbols and no text? JSON only: {"ok": true or false}')


def _get_json(url, params, http=requests):
    try:
        r = http.get(url, params=params, headers=UA, timeout=30)
        return r.json().get("hits", []) if r.ok else []
    except Exception:
        return []


def _clean(hit):
    return not (set(re.findall(r"[a-z]+", str(hit.get("tags", "")).lower())) & BANNED)


def _vision(cfg, thumb_url, http=requests):
    """True/False من Gemini، أو None لو مقدرش يتحقق."""
    key = config.gemini_key(cfg)
    if not key or not thumb_url:
        return None
    try:
        img = http.get(thumb_url, headers=UA, timeout=30).content
        r = http.post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
                      % config.gemini_model(cfg),
                      headers={"x-goog-api-key": key}, timeout=60,
                      json={"contents": [{"parts": [{"text": VISION_PROMPT}, {"inline_data": {
                          "mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]}],
                          "generationConfig": {"responseMimeType": "application/json"}})
        if not r.ok:
            return None
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        return bool(json.loads(re.sub(r"```(?:json)?", "", txt).strip()).get("ok"))
    except Exception:
        return None


def _candidates(key, kind, query, http=requests):
    base = {"key": key, "q": query, "per_page": 30, "safesearch": "true", "category": "nature"}
    if kind == "video":
        for h in _get_json("https://pixabay.com/api/videos/", base, http):
            v = h.get("videos", {})
            m = v.get("medium") or v.get("small") or {}
            if m.get("url") and m.get("width", 0) >= m.get("height", 1):
                yield h, "v%s" % h["id"], m["url"], m.get("thumbnail")
    else:
        base.update(image_type="photo", orientation="horizontal", min_width=1280)
        for h in _get_json("https://pixabay.com/api/", base, http):
            if h.get("largeImageURL"):
                yield h, "p%s" % h["id"], h["largeImageURL"], h.get("webformatURL")


def pick(cfg, count, work, log=print, asset_callback=None, http=requests, used_path=None,
         vision_fn=None):
    """قايمة [(مسار, 'video'|'photo')] بالتبادل بين فيديو وصورة."""
    key = config.pixabay_key(cfg)
    if not key:
        raise SystemExit("مفتاح Pixabay (pixabay_key) مش موجود في config.json")
    used_file = used_path or USED_FILE
    vision_fn = vision_fn or (lambda c, t: _vision(c, t, http))
    try:
        with open(used_file, encoding="utf-8") as f:
            used = json.load(f)
    except Exception:
        used = []

    queries = random.sample(QUERIES, len(QUERIES))
    out = []
    # المقارنة بالـuid بالظبط، مش بـ"in" على المسار: مسار العمل
    # نفسه بيدخل في المقارنة، ​فأي اسم مجلد فيه "p2" كان بيخلي الصورة
    # تتحسب مستخدمة قبل كده. ده كان بيخلي الاختبار يفشل مرة ويمرّ مرة.
    taken = set()
    tried = seen = rejected = 0
    for i in range(count * 3):
        if len(out) >= count:
            break
        kind = "video" if len(out) % 2 == 0 else "photo"
        tried += 1
        found = list(_candidates(key, kind, queries[i % len(queries)], http))
        seen += len(found)
        random.shuffle(found)
        found.sort(key=lambda c: c[1] in used)   # الجديد الأول
        for hit, uid, url, thumb in found[:8]:
            if not _clean(hit) or uid in taken or vision_fn(cfg, thumb) is False:
                rejected += 1
                continue
            path = os.path.join(work, "bg_%s.%s" % (uid, "mp4" if kind == "video" else "jpg"))
            try:
                r = http.get(url, headers=UA, timeout=180)
                if not r.ok or len(r.content) < 10000:
                    continue
                with open(path, "wb") as f:
                    f.write(r.content)
            except Exception:
                continue
            if asset_callback:
                try:
                    asset_callback({
                        "asset_type": "video" if kind == "video" else "image",
                        "role": "quran_background",
                        "provider": "pixabay",
                        "source_id": uid,
                        "source_url": hit.get("pageURL", ""),
                        "download_url": url,
                        "thumbnail_url": thumb or "",
                        "title": hit.get("tags", ""),
                        "author": hit.get("user", ""),
                        "author_id": hit.get("user_id", ""),
                        "tags": hit.get("tags", ""),
                        "duration_seconds": hit.get("duration") if kind == "video" else None,
                        "license_name": "Pixabay Content License",
                        "license_url": "https://pixabay.com/service/license-summary/",
                        "license_status": "review_required",
                        "license_metadata_source": "Pixabay API response",
                        "pixabay_page_id": hit.get("id"),
                        "pixabay_page_url": hit.get("pageURL", ""),
                        "rights_note": "يلزم مراجعة صفحة الأصل وشروط الترخيص والحقوق الإضافية؛ تسجيل اسم الترخيص ورابط ملخصه لا يمثل تصريحًا تجاريًا مستقلًا",
                    })
                except Exception as e:
                    log("Quran media ledger record failed: %s" % repr(e)[:100])
            out.append((path, kind))
            taken.add(uid)
            used = [u for u in used if u != uid] + [uid]
            log("خلفية %d/%d (%s)" % (len(out), count, "فيديو" if kind == "video" else "صورة"))
            break

    if not out:
        # السبب الحقيقي مش المفتاح (المفتاح اتأكد فوق): نت أو حد أو كلهم مرفوضين
        raise SystemExit("ملقتش خلفيات طبيعية: جربت %d استعلام، %d نتيجة، "
                         "والمرشحين المرفوضين %d (راجع النت أو حد Pixabay)"
                         % (tried, seen, rejected))
    with open(used_file, "w") as f:
        json.dump(used[-400:], f)
    return out
