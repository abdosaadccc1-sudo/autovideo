"""Pixabay (صور): بحث صور بترخيص Pixabay من نفس مفتاح المشروع.

موديول مستقل: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا النشر.

- المصدر: https://pixabay.com/api/ — نفس المفتاح اللي بيستخدمه البحث عن
  الكليبات (`/api/videos/`)، وبيتقري من `config.pixabay_key()` زي باقي المشروع.
- ترخيص Pixabay: الاستخدام التجاري مسموح، ومش شرط ذكر المصدر (ذكر المصدر
  بيتبعت في الحقل `creator` للاستخدام الطيب).
- من غير مفتاح: `[]` وسطر لوج واحد. المفتاح مش بيتطبع ولا بيتكتب في اللوج.
- أي فشل (شبكة، رد مش 200، JSON غلط) = `[]`. مفيش استثناء بيطلع.

الاستخدام من الطرفية:
    python -m autovideo.script.pixabay_images --query "mosque night" --count 5
"""
import json
import sys

import requests

from autovideo import config

BASE = "https://pixabay.com/api/"
SOURCE = "pixabay"
LICENSE = "pixabay-content-license"
TIMEOUT = 20
PER_PAGE = 20
MAX_PER_PAGE = 200

# الحقول اللي من غيرها النتيجة مش صالحة.
REQUIRED = ("id", "largeImageURL")


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def _http(http=None):
    return http if http is not None else requests


def _clean(hit):
    """نتيجة واحدة بالشكل الثابت، أو None لو ناقصة حاجة أساسية."""
    if not isinstance(hit, dict):
        return None
    for key in REQUIRED:
        if not str(hit.get(key) or "").strip():
            return None
    return {
        "id": str(hit.get("id")),
        "title": str(hit.get("tags") or "").strip(),
        "url": str(hit.get("largeImageURL") or ""),
        "thumbnail": str(hit.get("previewURL") or ""),
        "creator": str(hit.get("user") or ""),
        "license": LICENSE,
        "source": SOURCE,
        "width": hit.get("imageWidth") or "",
        "height": hit.get("imageHeight") or "",
        "page_url": str(hit.get("pageURL") or ""),
    }


def search(query, count=PER_PAGE, page=1, image_type="photo", orientation=None,
           http=None, log=print, timeout=TIMEOUT, key=None):
    """نتايج بحث Pixabay عن صور، أو [] لو حصل أي فشل."""
    q = str(query or "").strip()
    if not q:
        return []
    api_key = key if key is not None else config.pixabay_key()
    if not api_key:
        _say(log, "PIXABAY: مفيش مفتاح - البحث اتخطى")
        return []
    params = {
        "key": api_key,
        "q": q,
        "image_type": str(image_type or "photo"),
        "per_page": max(3, min(int(count or PER_PAGE), MAX_PER_PAGE)),
        "page": max(1, int(page or 1)),
        "safesearch": "true",
    }
    if orientation:
        params["orientation"] = str(orientation).strip().lower()
    try:
        response = _http(http).get(BASE, params=params, timeout=timeout)
    except Exception as e:
        _say(log, "PIXABAY: الشبكة فشلت - %r" % (e,))
        return []
    if getattr(response, "status_code", 0) != 200:
        _say(log, "PIXABAY: رد %s" % (getattr(response, "status_code", "?"),))
        return []
    try:
        payload = response.json()
    except Exception as e:
        _say(log, "PIXABAY: الرد مش JSON - %r" % (e,))
        return []
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        _say(log, "PIXABAY: الرد من غير hits")
        return []
    clean = [record for record in (_clean(hit) for hit in hits) if record is not None]
    _say(log, "PIXABAY: %d نتيجة، %d اتشالت (ناقصة معرّف أو رابط)"
         % (len(clean), len(hits) - len(clean)))
    return clean


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="بحث صور Pixabay")
    parser.add_argument("--query", required=True)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--orientation", default=None)
    args = parser.parse_args(argv)
    results = search(args.query, count=args.count, orientation=args.orientation)
    if not results:
        print("مفيش نتايج")
        return 1
    for item in results:
        print(json.dumps({k: item[k] for k in ("id", "title", "url")},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
