"""Openverse: بحث صور بترخيص واضح من API عام، من غير مفتاح.

موديول مستقل: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا من النشر.

- المصدر: https://api.openverse.org/v1/images/ (Openverse، مشروع WordPress).
- مفتاح مش مطلوب للاستخدام العادي (فيه حد للمعدل). لو `OPENVERSE_TOKEN` موجود
  بيتبعت كـBearer وبياخد حد أعلى.
- كل نتيجة لازم يكون معاها: id، ورابط صورة، وترخيص. اللي ناقصه واحد من دول
  بيتشال — صورة من غير ترخيص معروف مش صالحة للاستخدام في فيديو.
- أي فشل (شبكة، رد مش 200، JSON غلط) = [] وسطر لوج واحد. مفيش استثناء بيطلع.

الاستخدام من الطرفية:
    python -m autovideo.script.openverse --query "mosque at night" --count 5
"""
import json
import os
import sys

import requests

BASE = "https://api.openverse.org/v1/images/"
SOURCE = "openverse"
TIMEOUT = 20
PAGE_SIZE = 20

# الحقول اللي من غيرها النتيجة مش صالحة.
REQUIRED = ("id", "url", "license")

# الحقول اللي بنرجّعها، بأسماء ثابتة مهما اتغيّر شكل الرد.
FIELDS = ("id", "title", "url", "thumbnail", "creator", "creator_url",
          "license", "license_version", "license_url", "attribution",
          "source", "provider", "width", "height", "foreign_landing_url",
          "filetype")


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def _http(http=None):
    return http if http is not None else requests


def _headers():
    token = (os.environ.get("OPENVERSE_TOKEN") or "").strip()
    return {"Authorization": "Bearer %s" % token} if token else {}


def _clean(item):
    """نتيجة واحدة بالشكل الثابت، أو None لو ناقصة حاجة أساسية."""
    if not isinstance(item, dict):
        return None
    for key in REQUIRED:
        if not str(item.get(key) or "").strip():
            return None
    record = {}
    for key in FIELDS:
        value = item.get(key)
        record[key] = value if value is not None else ""
    record["id"] = str(record["id"])
    record["license"] = str(record["license"]).strip().lower()
    record["source"] = str(record.get("source") or SOURCE)
    return record


def search(query, count=PAGE_SIZE, page=1, license=None, http=None,
           log=print, timeout=TIMEOUT):
    """نتايج بحث Openverse، أو [] لو حصل أي فشل.

    `license` فلتر اختياري بكود الترخيص (مثال: "cc0"، "by"، "by-sa").
    """
    q = str(query or "").strip()
    if not q:
        return []
    params = {"q": q, "page_size": max(1, min(int(count or PAGE_SIZE), 100)),
              "page": max(1, int(page or 1))}
    if license:
        params["license"] = str(license).strip().lower()
    try:
        response = _http(http).get(BASE, params=params, headers=_headers(),
                                   timeout=timeout)
    except Exception as e:
        _say(log, "OPENVERSE: الشبكة فشلت - %r" % (e,))
        return []
    if getattr(response, "status_code", 0) != 200:
        _say(log, "OPENVERSE: رد %s" % (getattr(response, "status_code", "?"),))
        return []
    try:
        payload = response.json()
    except Exception as e:
        _say(log, "OPENVERSE: الرد مش JSON - %r" % (e,))
        return []
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        _say(log, "OPENVERSE: الرد من غير results")
        return []
    clean = []
    for item in results:
        record = _clean(item)
        if record is not None:
            clean.append(record)
    dropped = len(results) - len(clean)
    _say(log, "OPENVERSE: %d نتيجة، %d اتشالت (ناقصة ترخيص أو معرّف)"
         % (len(clean), dropped))
    return clean


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="بحث صور Openverse")
    parser.add_argument("--query", required=True)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--license", default=None)
    args = parser.parse_args(argv)
    results = search(args.query, count=args.count, license=args.license)
    if not results:
        print("مفيش نتايج")
        return 1
    for item in results:
        print(json.dumps({k: item[k] for k in ("id", "title", "license", "url")},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
