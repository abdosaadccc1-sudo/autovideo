"""صور حقيقية مطابقة للموضوع من Wikimedia Commons (من غير مفتاح)، بفلترة ترخيص + تحقق بالرؤية."""
import json, os, re
from io import BytesIO
import requests
from autovideo.media import stock_pick

UA = {"User-Agent": "autovideo/1.0 (personal documentary project)"}
OK_LIC = re.compile(r"^(public domain|pd\b|cc0\b|cc[- ]by(-sa)?\b|creative commons attribution)", re.I)
BAD_LIC = re.compile(r"\b(nc|nd)\b|non-?commercial|no[- ]deriv|fair use|gfdl only", re.I)


def _clean(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _search(q, n=20):
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": q + " filetype:bitmap", "gsrnamespace": 6, "gsrlimit": n,
            "prop": "imageinfo", "iiprop": "url|mime|size|extmetadata", "iiurlwidth": 1280},
            headers=UA, timeout=40)
        pages = (r.json().get("query") or {}).get("pages", {}) if r.ok else {}
    except Exception:
        return []
    out = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        ii = (p.get("imageinfo") or [{}])[0]
        em = ii.get("extmetadata") or {}
        lic = (em.get("LicenseShortName") or {}).get("value", "")
        if ii.get("mime") not in ("image/jpeg", "image/png") or not ii.get("thumburl"):
            continue
        w, h = ii.get("width", 0), ii.get("height", 0)
        if w < 1280 or h <= 0 or w / h < 1.3:       # بس صور عريضة وجودة كافية
            continue
        if not OK_LIC.search(lic) or BAD_LIC.search(lic):
            continue
        title = re.sub(r"^File:|\.\w+$", "", p.get("title", ""))
        artist_full = _clean((em.get("Artist") or {}).get("value", ""))
        out.append({
            "id": "cm%s" % p.get("pageid"),
            "title": title,
            "words": stock_pick._words(title.replace("_", " ")),
            "thumb": ii["thumburl"],
            "page": ii.get("descriptionurl", ""),
            "file_url": ii.get("url", ""),
            "license": lic,
            "license_url": (em.get("LicenseUrl") or {}).get("value", ""),
            "license_version": (em.get("LicenseVersion") or {}).get("value", ""),
            "usage_terms": _clean((em.get("UsageTerms") or {}).get("value", "")),
            "attribution_required": (em.get("AttributionRequired") or {}).get("value", ""),
            "credit": _clean((em.get("Credit") or {}).get("value", "")),
            "artist": artist_full[:60],
            "artist_full": artist_full
        })
    return out


def _add_credit(work, c):
    path = os.path.join(work, "credits.json")
    try:
        cur = json.load(open(path, encoding="utf-8"))
    except Exception:
        cur = []
    cur.append({"title": c["title"][:80], "artist": c["artist"], "license": c["license"], "url": c["page"]})
    json.dump(cur, open(path, "w", encoding="utf-8"), ensure_ascii=False)


def pick_photo(cfg, model, work, topic_en, query, out_path, log=print,
               asset_callback=None, used=None):
    if not cfg.get("commons", True) or not query:
        return False
    from PIL import Image, ImageOps
    used_ids = stock_pick._load_used(used)
    want = stock_pick._words(query) | stock_pick._words(topic_en)
    subject = stock_pick._words(topic_en)
    qs = [query] + ([(topic_en + " " + query)[:100], topic_en] if topic_en else [])
    seen, cands = set(), []
    for q in qs:
        for c in _search(q):
            if c["id"] in seen or c["id"] in used_ids:
                continue
            seen.add(c["id"])
            score = len(c["words"] & want) + 2 * len(c["words"] & subject)
            if score >= 1:
                cands.append((score, c))
    cands.sort(key=lambda x: -x[0])
    for score, c in cands[:5]:
        try:
            r = requests.get(c["thumb"], headers=UA, timeout=90)
            if not (r.ok and len(r.content) > 5000):
                continue
            ok = stock_pick._vision_match(cfg, model, r.content, topic_en, query)
            if ok is False:
                log("commons %s rejected by vision (%s)" % (c["id"], c["title"][:50]))
                continue
            if ok is None and score < 2:
                continue
            with Image.open(BytesIO(r.content)) as im:
                buf = BytesIO()
                ImageOps.fit(im.convert("RGB"), (1280, 720)).save(buf, "JPEG", quality=92)
            with open(out_path, "wb") as f:
                f.write(buf.getvalue())
            used_ids.add(c["id"])
            stock_pick._save_used(used, used_ids)
            _add_credit(work, c)
            if asset_callback:
                try:
                    asset_callback({
                        "asset_type": "image",
                        "role": "scene_background",
                        "provider": "wikimedia_commons",
                        "source_id": c["id"],
                        "source_url": c["page"],
                        "file_url": c.get("file_url", ""),
                        "download_url": c["thumb"],
                        "title": c["title"],
                        "author": c.get("artist_full") or c.get("artist", ""),
                        "credit": c.get("credit", ""),
                        "license_name": c["license"],
                        "license_url": c.get("license_url", ""),
                        "license_version": c.get("license_version", ""),
                        "usage_terms": c.get("usage_terms", ""),
                        "attribution_required": c.get("attribution_required", ""),
                        "license_status": "review_required",
                        "rights_note": "تم اجتياز فلتر الترخيص الأولي؛ يلزم التحقق من صفحة الملف وشروط الترخيص والحقوق الإضافية"
                    })
                except Exception as e:
                    log("media ledger record failed: %s" % repr(e)[:100])
            log("commons photo %s accepted (score %d, vision=%s): %s" % (c["id"], score, ok, c["title"][:50]))
            return True
        except Exception as e:
            log("commons candidate failed: %s" % repr(e)[:60])
    return False
