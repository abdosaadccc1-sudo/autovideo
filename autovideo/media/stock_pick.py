"""اختيار فيديو ستوك مطابق للموضوع فعلا: بحث دقيق + فلترة بالتاجات + تحقق بالرؤية (Gemini).

منقول حرفياً من stock_pick.py القديم. بيتنادى بس لما ai_first مقفول في
config.json؛ غير كده صور AI هي المسار الأساسي.
"""
import base64, json, os, re, requests

STOP = {"the", "and", "with", "from", "that", "this", "ancient", "old", "view", "scene",
        "shot", "video", "footage", "aerial", "close", "background"}


def _words(s):
    return {w for w in re.findall(r"[a-z]{3,}", str(s).lower()) if w not in STOP}


def _used_path(work):
    return os.path.join(work, "used_stock.json")


def _load_used(work):
    try:
        return set(json.load(open(_used_path(work))))
    except Exception:
        return set()


def _save_used(work, used):
    try:
        json.dump(sorted(used), open(_used_path(work), "w"))
    except Exception:
        pass


def _search(key, q, n=30):
    try:
        r = requests.get("https://pixabay.com/api/videos/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"},
                         params={"key": key, "q": q[:100], "per_page": n, "safesearch": "true"},
                         timeout=30)
        return r.json().get("hits", []) if r.ok else []
    except Exception:
        return []


def _thumb_bytes(hit):
    v = hit.get("videos", {})
    for k in ("tiny", "small", "medium"):
        u = (v.get(k) or {}).get("thumbnail")
        if u:
            try:
                r = requests.get(u, timeout=30)
                if r.ok and len(r.content) > 1000:
                    return r.content
            except Exception:
                pass
    return None


def _vision_match(cfg, model, img, topic_en, query):
    """يسأل Gemini: هل الفريم ده فعلا بيعرض الموضوع؟ يرجع True/False/None (None = مقدرش يتحقق)."""
    key = cfg.get("gemini_key")
    if not key:
        return None
    prompt = (
        "You are a strict stock-footage editor for a documentary about: %s.\n"
        "This shot must show: %s.\n"
        "Does the image clearly show that exact subject? If the subject is a specific landmark, "
        "place, animal or event, a DIFFERENT landmark/place/animal (e.g. Great Wall instead of "
        "pyramids) or a generic unrelated scene means false. "
        'Answer JSON only: {"match": true or false}' % (topic_en or query, query))
    body = {"contents": [{"parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(img).decode()}}]}],
        "generationConfig": {"responseMimeType": "application/json"}}
    try:
        r = requests.post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                          headers={"x-goog-api-key": key}, json=body, timeout=60)
        if not r.ok:
            return None
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
        return bool(json.loads(txt).get("match"))
    except Exception:
        return None


def _record_asset(callback, asset):
    if not callback:
        return
    try:
        callback(asset)
    except Exception as e:
        print("media ledger record failed:", repr(e)[:160])


def _pick_pixabay(cfg, model, work, topic_en, query, out_path, log=print, asset_callback=None):
    """يرجع out_path لو لقى فيديو مطابق، وإلا None (والمشهد يكمل بصور AI)."""
    key = cfg.get("pixabay_key")
    if not key or not query:
        return None
    used = _load_used(work)
    scene_words = _words(query)
    subject = _words(topic_en)
    queries = [query]
    if topic_en:
        queries.append((topic_en + " " + query)[:100])
        queries.append(topic_en)
        queries.append((topic_en + " cinematic")[:100])
        queries.append((topic_en + " background")[:100])
        queries.append("documentary b-roll " + topic_en)
    seen, cands = set(), []
    for q in queries:
        for h in _search(key, q):
            if h["id"] in seen or h["id"] in used:
                continue
            seen.add(h["id"])
            tags = _words(h.get("tags", ""))
            score = 3 * len(tags & scene_words) + len(tags & subject)
            if score >= 0 and h.get("duration", 0) >= 3:
                cands.append((score, h))
    cands.sort(key=lambda x: -x[0])
    for score, h in cands[:8]:
        img = _thumb_bytes(h)
        ok = _vision_match(cfg, model, img, topic_en, query) if img else None
        if ok is False:
            log("stock %s rejected: visual match not confirmed (tags: %s)" % (h["id"], h.get("tags", "")[:50]))
            continue
        v = h["videos"]
        url = (v.get("medium") or v.get("large") or v.get("small") or {}).get("url")
        if not url:
            continue
        try:
            r = requests.get(url, timeout=120)
            if r.ok and len(r.content) > 10000:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                _record_asset(asset_callback, {
                    "asset_type": "video",
                    "role": "scene_background",
                    "provider": "pixabay",
                    "source_id": str(h.get("id", "")),
                    "source_url": h.get("pageURL"),
                    "download_url": url,
                    "author": h.get("user"),
                    "author_id": h.get("user_id"),
                    "tags": h.get("tags"),
                    "duration_seconds": h.get("duration"),
                    "license_name": "Pixabay Content License",
                    "license_status": "review_required",
                    "rights_note": "يلزم مراجعة شروط Pixabay والحقوق الإضافية المحتملة للأشخاص والعلامات والممتلكات"
                })
                used.add(h["id"])
                _save_used(work, used)
                log("stock video %s accepted (score %d, vision=%s)" % (h["id"], score, ok))
                return out_path
        except Exception:
            continue
    return None


def _pick_nasa(cfg, model, work, topic_en, query, out_path, log=print, asset_callback=None):
    if not cfg.get("nasa_fallback", True) or not query:
        return None
    ua = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}
    used = _load_used(work)
    try:
        r = requests.get("https://images-api.nasa.gov/search",
                         params={"q": query[:100], "media_type": "video"}, headers=ua, timeout=30)
        items = (r.json().get("collection") or {}).get("items", []) if r.ok else []
    except Exception:
        return None
    for it in items[:8]:
        d = (it.get("data") or [{}])[0]
        nid = "nasa_" + str(d.get("nasa_id", ""))
        if nid in used:
            continue
        thumb = ((it.get("links") or [{}])[0]).get("href")
        img = None
        try:
            if thumb:
                tr = requests.get(thumb, headers=ua, timeout=30)
                if tr.ok and len(tr.content) > 1000:
                    img = tr.content
        except Exception:
            pass
        if img is None:
            continue
        if _vision_match(cfg, model, img, topic_en, query) is False:
            continue
        try:
            files = requests.get(it["href"], headers=ua, timeout=30).json()
        except Exception:
            continue
        url = None
        for tag in ("~large.mp4", "~medium.mp4", "~small.mp4"):
            for u in files:
                if isinstance(u, str) and u.endswith(tag):
                    url = u
                    break
            if url:
                break
        if not url:
            continue
        url = url.replace("http://", "https://").replace(" ", "%20")
        try:
            vr = requests.get(url, headers=ua, timeout=180)
            if vr.ok and len(vr.content) > 10000:
                with open(out_path, "wb") as f:
                    f.write(vr.content)
                _record_asset(asset_callback, {
                    "asset_type": "video",
                    "role": "scene_background",
                    "provider": "nasa",
                    "source_id": nid,
                    "source_url": it.get("href"),
                    "metadata_url": it.get("href"),
                    "download_url": url,
                    "title": d.get("title"),
                    "description": d.get("description"),
                    "author": d.get("photographer") or d.get("secondary_creator"),
                    "photographer": d.get("photographer"),
                    "secondary_creator": d.get("secondary_creator"),
                    "center": d.get("center"),
                    "location": d.get("location"),
                    "keywords": d.get("keywords", []),
                    "date_created": d.get("date_created"),
                    "media_type": d.get("media_type"),
                    "nasa_id": d.get("nasa_id"),
                    "license_status": "review_required",
                    "rights_note": "NASA item-level rights must be checked; third-party material may have separate copyright restrictions."
                })
                used.add(nid)
                _save_used(work, used)
                log("nasa video %s accepted" % nid)
                return out_path
        except Exception:
            continue
    return None


def pick_video(cfg, model, work, topic_en, query, out_path, log=print, asset_callback=None):
    res = _pick_pixabay(cfg, model, work, topic_en, query, out_path, log, asset_callback)
    if res:
        return res
    try:
        return _pick_nasa(cfg, model, work, topic_en, query, out_path, log, asset_callback)
    except Exception as e:
        log("nasa fallback failed: %r" % (e,))
        return None
