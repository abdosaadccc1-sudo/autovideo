"""اختيار فيديو ستوك مطابق للموضوع فعلا: بحث دقيق + فلترة بالتاجات + تحقق بالرؤية (Gemini).

منقول حرفياً من stock_pick.py القديم. بيتنادى بس لما ai_first مقفول في
config.json؛ غير كده صور AI هي المسار الأساسي.
"""
import base64, json, os, re, threading, requests

from autovideo.media import depiction, relevance

STOP = {"the", "and", "with", "from", "that", "this", "ancient", "old", "view", "scene",
        "shot", "video", "footage", "aerial", "close", "background"}


def _words(s):
    return {w for w in re.findall(r"[a-z]{3,}", str(s).lower()) if w not in STOP}


# أنواع المشاهد اللي يسمح لها بفيديو ستوك: طبيعة وفضاء وعمارة عامة، من غير ناس
VIDEO_OK = {"nature", "landscape", "sky", "cloud", "clouds", "sunset", "sunrise",
            "water", "sea", "ocean", "waves", "river", "lake", "waterfall",
            "desert", "sand", "dunes", "rain", "storm", "lightning", "fire",
            "flames", "volcano", "mountain", "mountains", "forest", "trees",
            "snow", "ice", "wind", "fog", "cave", "space", "stars", "galaxy",
            "nebula", "moon", "planet", "architecture", "building", "buildings",
            "ruins", "cityscape", "skyline", "aerial"}

# أي كلمة من دول في المشهد => ممنوع فيديو، مهما كان النوع
VIDEO_NEVER = {"people", "person", "man", "men", "woman", "women", "child",
               "children", "crowd", "family", "face", "faces", "hands", "soldier",
               "soldiers", "army", "battle", "war", "sword", "fight", "king",
               "prophet", "messenger", "angel", "jesus", "mary", "moses",
               "pharaoh", "dajjal", "mosque", "kaaba", "mecca", "medina",
               "quran", "koran", "prayer", "praying", "worship", "church",
               "temple", "statue", "idol", "grave", "tomb", "shrine",
               "festival", "dance", "music", "alcohol", "wine", "blood",
               "corpse", "skull", "caravan", "market", "bazaar", "street",
               "procession", "pilgrim", "pilgrims", "worshippers", "monk",
               "priest", "idols", "statues"}


# أنواع مشاهد شمالية/باردة: مقطع غابة ثلجية في فيديو صحراوي مش «طبيعة»، ده
# مشهد من مناخ تاني (حصل في تشغيل #35: غابة ثلجية في فيديو عن التاريخ الإسلامي).
COLD_TYPES = {"forest", "trees", "tree", "woods", "woodland", "pine", "spruce",
              "maple", "autumn", "foliage", "leaf", "leaves", "snow", "snowy",
              "snowfall", "ice", "icy", "glacier", "polar", "arctic", "antarctic",
              "tundra", "winter", "frost", "frozen", "blizzard", "hail", "lake"}

# أنواع المشاهد اللي تناسب قناة صحراوية لما التعليق مايديش إشارة
ARID_TYPES = {"desert", "sand", "dunes", "dune", "rock", "rocks", "stone", "ruins",
              "mountain", "mountains", "canyon", "cliff", "sky", "clouds", "sea",
              "ocean", "water", "waves", "river", "night", "stars", "space",
              "sunset", "sunrise", "moon", "galaxy", "nebula"}


def _cold_words():
    """كلمات البرد/الشتاء (نفس قايمة مسار الصور، مستوردة عند الحاجة)."""
    try:
        from autovideo.media import images as _images
        return _images.COLD_WORDS
    except Exception:
        return ("snow", "winter", "ice", "cold", "ثلج", "شتاء", "جليد", "برد")


def _scene_text(scene):
    return " ".join(str((scene or {}).get(k) or "")
                    for k in ("narration", "tts", "image_prompt", "search_query")).lower()


def climate_mismatch(scene, query, hit):
    """سبب رفض المقطع لمناخ المشهد، أو "" لو مناسب.

    المشهد اللي بيتكلم عن شتاء/برد مسموح له بالغابات والثلج؛ غيره لأ، إلا لو
    المشهد نفسه طبيعته شمالية.
    """
    text = _scene_text(scene)
    if any(w in text for w in _cold_words()):
        return ""
    words = set(re.findall(r"[a-z]{3,}",
                           (str(query or "") + " " + str((hit or {}).get("tags") or "")).lower()))
    bad = sorted(words & COLD_TYPES)
    return ", ".join(bad[:3])


def video_ok(scene):
    """هل نوع المشهد يسمح بفيديو ستوك؟ بيرجع (True/False, السبب).

    قايمة بيضاء محافظة: طبيعة/فضاء/عمارة عامة بس، وأي إشارة لناس أو موضوع
    ديني أو حدث تاريخي بترجّع المشهد للصورة المولّدة.
    """
    text = " ".join(str(scene.get(k) or "")
                    for k in ("search_query", "image_prompt")).lower()
    words = set(re.findall(r"[a-z]{3,}", text))
    bad = sorted(words & VIDEO_NEVER)
    if bad:
        return False, "scene mentions " + ", ".join(bad[:3])
    good = sorted(words & VIDEO_OK)
    if not good:
        return False, "scene type is not nature/space/architecture"
    return True, "scene type: " + ", ".join(good[:3])


def _simpler_queries(query, topic_en=""):
    """الاستعلام زي ما هو، وبعده نسخ أبسط منه: «desert ruins» -> «ruins» -> «desert».

    البحث بترجع فاضية كتير للمواضيع الدينية/التاريخية، والاستعلام المركّب
    هو أول حاجة بتفشل. الأبسط بيجيب حاجة قريبة بدل ما المشهد يخرج بلا ميديا.
    """
    q = " ".join(str(query or "").split())
    out = [q] if q else []
    words = [w for w in re.findall(r"[a-z]{3,}", q.lower()) if w not in STOP]
    for cand in (" ".join(words[-1:]), " ".join(words[:1])):
        if cand and cand not in out:
            out.append(cand)
    topic = str(topic_en or "").strip().lower()
    if topic and topic not in out:
        out.append(topic)
    return out


def _used_path(work):
    return os.path.join(work, "used_stock.json")


def _load_used(used):
    """المعرفات المستخدمة: قايمة مشتركة على المهمة (state.json) أو ملف في work."""
    if isinstance(used, list):
        return set(str(x) for x in used)
    try:
        return set(json.load(open(_used_path(used))))
    except Exception:
        return set()


def _save_used(used, ids):
    if isinstance(used, list):
        have = set(str(x) for x in used)
        for i in sorted(set(str(x) for x in ids) - have):
            used.append(i)
        del used[:-400]
        return
    try:
        json.dump(sorted(ids), open(_used_path(used), "w"))
    except Exception:
        pass


# المشاهد بتتنفذ على عاملين متوازيين، وقايمة الاستخدام بتتقرا في أول النداء،
# فاتنين كانوا بيختاروا نفس المقطع ثم يسجلوه بعد ما اتنزّل (اتكرر في تشغيل #30
# عند 20 و100 ثانية). الحجز بيحصل قبل التنزيل، فمقطع واحد مايتاخدش مرتين.
_CLAIM_LOCK = threading.Lock()
_CLAIMED = set()


def _claim(used, vid):
    """يحجز معرف مقطع قبل تنزيله. False لو مستخدم في المهمة أو محجوز دلوقتي."""
    vid = str(vid)
    with _CLAIM_LOCK:
        if vid in _load_used(used) or vid in _CLAIMED:
            return False
        _CLAIMED.add(vid)
        return True


def _unclaim(vid):
    """يسيب الحجز لما المقطع يترفض، عشان مشهد تاني يقدر يستخدمه."""
    with _CLAIM_LOCK:
        _CLAIMED.discard(str(vid))


def _release_claims():
    """تفريغ الحجوزات (بين التشغيلات في نفس العملية، وفي الاختبارات)."""
    with _CLAIM_LOCK:
        _CLAIMED.clear()


def _add_video_credit(work, hit, url):
    """سطر نسبة لمقطع Pixabay في credits.json (بيظهر في وصف الفيديو)."""
    path = os.path.join(work, "credits.json")
    try:
        cur = json.load(open(path, encoding="utf-8"))
        if not isinstance(cur, list):
            cur = []
    except Exception:
        cur = []
    cur.append({"title": (hit.get("tags") or "Pixabay clip")[:80],
                "artist": hit.get("user") or "",
                "license": "Pixabay Content License",
                "url": hit.get("pageURL") or url,
                "provider": "pixabay", "kind": "video"})
    try:
        json.dump(cur, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass


# كاش للبحث في نفس التشغيل: المشاهد بتشارك نفس استعلامات الموضوع، ومن غير
# الكاش الواحد كان بيبعت ~200 طلب لـPixabay في الفيديو الواحد وياخد 429.
_SEARCH_CACHE = {}


def _search(key, q, n=30):
    ck = (str(key)[-8:], str(q).lower(), n)
    if ck in _SEARCH_CACHE:
        return _SEARCH_CACHE[ck]
    try:
        r = requests.get("https://pixabay.com/api/videos/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"},
                         params={"key": key, "q": q[:100], "per_page": n, "safesearch": "true"},
                         timeout=30)
        hits = r.json().get("hits", []) if r.ok else []
    except Exception:
        hits = []
    _SEARCH_CACHE[ck] = hits
    return hits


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


def _pick_pixabay(cfg, model, work, topic_en, query, out_path, log=print,
                  asset_callback=None, used=None, min_secs=0.0, max_checks=3,
                  index=None, scene=None):
    """يرجع out_path لو لقى فيديو مطابق، وإلا None (والمشهد يكمل بصور AI)."""
    key = cfg.get("pixabay_key")
    if not key or not query:
        return None
    used_ids = _load_used(used)
    # اسم النبي/الصحابي مايدخلش استعلام بحث، حتى في استعلامات الموضوع
    topic_en = depiction.strip_names(topic_en)
    query = depiction.strip_names(query) or depiction.safe_query({"search_query": ""})
    scene_words = _words(query)
    subject = _words(topic_en)
    queries = _simpler_queries(query, topic_en)
    if topic_en:
        queries.append((topic_en + " " + query)[:100])
        queries.append(topic_en)
    queries = queries[:6]
    seen, cands, seen_used = set(), [], 0
    rejected_climate = 0
    rejected_type = 0
    for qi, q in enumerate(queries):
        for h in _search(key, q):
            if h["id"] in seen:
                continue
            seen.add(h["id"])
            # المعرف في القايمة مخزّن كنص، ومعرف Pixabay رقم: المقارنة لازم
            # تبقى نصية، وإلا الفلتر مايمسكش حاجة أصلًا (سبب تكرار مقطع #30).
            if str(h["id"]) in used_ids:
                seen_used += 1
                continue
            bad = climate_mismatch(scene, q, h)
            if bad:
                rejected_climate += 1
                if rejected_climate <= 3:
                    log("stock scene %s: type %s -> rejected (climate mismatch), trying %s"
                        % (index + 1 if isinstance(index, int) else "?",
                           bad, queries[qi + 1] if qi + 1 < len(queries) else "an image"))
                continue
            tags = _words(h.get("tags", ""))
            # مطابقة مع موضوع المشهد نفسه: تاجات المقطع لازم تتقاطع معاه،
            # والحيوان/الشخص/الكرتون في مشهد مالوش فيهم = رفض
            rel = relevance.score(scene if isinstance(scene, dict) else {"search_query": query},
                                  h.get("tags", ""), "")
            if rel["reject"]:
                rejected_type += 1
                if rejected_type <= 3:
                    log("stock scene %s: clip %s rejected (%s, tags: %s)"
                        % (index + 1 if isinstance(index, int) else "?", h["id"],
                           rel["reject"], str(h.get("tags") or "")[:50]))
                continue
            score = rel["score"] + len(tags & subject)
            # لما التعليق مايديش إشارة، الأنواع الجافة/الصحراوية بتتقّدم
            if tags & ARID_TYPES:
                score += 2
            # لازم المقطع يغطي المشهد، عشان ما نلفّش مقطع 4 ثواني على 11 ثانية
            need = max(3.0, float(min_secs or 0))
            if float(h.get("duration") or 0) >= need:
                cands.append((score, h, q))
    cands.sort(key=lambda x: -x[0])
    if not cands:
        if seen_used:
            log("stock: no unused clip for scene %s, using an image instead"
                % (index + 1 if isinstance(index, int) else "?"))
        else:
            log("no stock clip >= %.1fs for %r (tried: %s)"
                % (max(3.0, float(min_secs or 0)), query, ", ".join(queries)))
        return None
    for score, h, q in cands[:max_checks]:
        if not _claim(used, h["id"]):
            log("stock %s already used in this job, skipping" % h["id"])
            continue
        img = _thumb_bytes(h)
        ok = _vision_match(cfg, model, img, topic_en, query) if img else None
        if ok is False:
            _unclaim(h["id"])
            log("stock %s rejected: visual match not confirmed (tags: %s)" % (h["id"], h.get("tags", "")[:50]))
            continue
        v = h["videos"]
        try:
            want_w = int(str(cfg.get("video_res", "1280x720")).lower().split("x")[0])
        except Exception:
            want_w = 1280
        order = ("large", "medium", "small") if want_w >= 1280 else ("medium", "large", "small")
        url = None
        for key_name in order:
            url = (v.get(key_name) or {}).get("url")
            if url:
                break
        if not url:
            _unclaim(h["id"])
            continue
        try:
            r = requests.get(url, timeout=120)
            if r.ok and len(r.content) > 10000:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                _add_video_credit(work, h, url)
                _record_asset(asset_callback, {
                    "asset_type": "video",
                    "role": "scene_background",
                    "provider": "pixabay",
                    "title": (h.get("tags") or "Pixabay clip")[:80],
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
                used_ids.add(h["id"])
                _save_used(used, used_ids)
                log("stock video %s accepted (query=%r, tags=%r, score %d, %ss, vision=%s)"
                    % (h["id"], q, str(h.get("tags") or "")[:60], score,
                       h.get("duration"), ok))
                return out_path
            _unclaim(h["id"])
        except Exception:
            _unclaim(h["id"])
            continue
    return None


def _pick_nasa(cfg, model, work, topic_en, query, out_path, log=print,
               asset_callback=None, used=None, min_secs=0.0, max_checks=3, index=None):
    if not cfg.get("nasa_fallback", True) or not query:
        return None
    ua = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}
    used_ids = _load_used(used)
    try:
        r = requests.get("https://images-api.nasa.gov/search",
                         params={"q": query[:100], "media_type": "video"}, headers=ua, timeout=30)
        items = (r.json().get("collection") or {}).get("items", []) if r.ok else []
    except Exception:
        return None
    for it in items[:max(1, int(max_checks))]:
        d = (it.get("data") or [{}])[0]
        nid = "nasa_" + str(d.get("nasa_id", ""))
        if nid in used_ids:
            continue
        if not _claim(used, nid):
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
            _unclaim(nid)
            continue
        if _vision_match(cfg, model, img, topic_en, query) is False:
            _unclaim(nid)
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
            _unclaim(nid)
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
                used_ids.add(nid)
                _save_used(used, used_ids)
                log("nasa video %s accepted" % nid)
                return out_path
            _unclaim(nid)
        except Exception:
            _unclaim(nid)
            continue
    return None


def pick_video(cfg, model, work, topic_en, query, out_path, log=print,
               asset_callback=None, used=None, min_secs=0.0, max_checks=3, scene=None,
               index=None):
    query = depiction.strip_names(query)
    res = _pick_pixabay(cfg, model, work, topic_en, query, out_path, log,
                        asset_callback, used=used, min_secs=min_secs,
                        max_checks=max_checks, index=index, scene=scene)
    if res:
        return res
    try:
        return _pick_nasa(cfg, model, work, topic_en, query, out_path, log,
                          asset_callback, used=used, min_secs=min_secs,
                          max_checks=max_checks, index=index)
    except Exception as e:
        log("nasa fallback failed: %r" % (e,))
        return None
