"""Google Trends: اللي الناس بتدوّر عليه دلوقتي، من الـRSS الرسمي ومن غير مفتاح.

موديول استشاري: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا من النشر، ومفيش
قرار بيتاخد منه لوحده. الغرض إن اختيار الموضوع يبقى مبني على طلب حقيقي مش
على دماغنا.

- المصدر: https://trends.google.com/trending/rss?geo=<geo> — RSS عام، مفيش
  مفتاح ولا حزمة زيادة (بنقرا بـ`xml.etree` من المكتبة القياسية).
- التطبيع: كل عنصر بيرجع بالشكل الثابت {title, traffic, pub_date, news_title,
  news_url, link}. العنصر اللي مفيش فيه عنوان بيتشال.
- `suggest()` بتقارن قايمة مواضيع بتاعتنا بالترندات وترجّع المطابقات بس،
  للمراجعة البشرية. مش بتغيّر أي جدولة ومش بتختار بدل حد.
- الفشل مقفول: أي خطأ (شبكة، رد مش 200، XML غلط) = [] وسطر لوج واحد.

الاستخدام من الطرفية:
    python -m autovideo.script.trends --geo EG --limit 10
    python -m autovideo.script.trends --geo EG --topics "الصبر,الهجرة"
"""
import json
import sys
import xml.etree.ElementTree as ET

import requests

BASE = "https://trends.google.com/trending/rss"
SOURCE = "google-trends"
TIMEOUT = 20
DEFAULT_GEO = "EG"
NS = {"ht": "https://trends.google.com/trending/rss"}


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def _http(http=None):
    return http if http is not None else requests


def _text(node, path):
    found = node.find(path, NS)
    if found is None:
        return ""
    return " ".join((found.text or "").split())


def _clean(item):
    """عنصر RSS واحد بالشكل الثابت، أو None لو مفيش عنوان."""
    title = _text(item, "title")
    if not title:
        return None
    return {
        "title": title,
        "traffic": _text(item, "ht:approx_traffic"),
        "pub_date": _text(item, "pubDate"),
        "news_title": _text(item, "ht:news_item/ht:news_item_title"),
        "news_url": _text(item, "ht:news_item/ht:news_item_url"),
        "link": _text(item, "link"),
    }


def parse(xml_text, limit=10):
    """قايمة الترندات من نص RSS. XML غلط = []."""
    if not str(xml_text or "").strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return []
    channel = root.find("channel")
    if channel is None:
        return []
    items = []
    for item in channel.findall("item"):
        record = _clean(item)
        if record is not None:
            items.append(record)
        if limit and len(items) >= max(1, int(limit)):
            break
    return items


def trending(geo=DEFAULT_GEO, limit=10, http=None, log=print, timeout=TIMEOUT):
    """ترندات بلد معيّن، أو [] لو حصل أي فشل."""
    params = {"geo": str(geo or DEFAULT_GEO).strip().upper()}
    try:
        response = _http(http).get(BASE, params=params, timeout=timeout)
    except Exception as e:
        _say(log, "TRENDS: الشبكة فشلت - %r" % (e,))
        return []
    status = getattr(response, "status_code", 0)
    if status != 200:
        _say(log, "TRENDS: رد %s" % (status,))
        return []
    body = getattr(response, "text", "")
    items = parse(body, limit=limit)
    if not items:
        _say(log, "TRENDS: مفيش عناصر في الرد")
        return []
    _say(log, "TRENDS: %d ترند لـ%s" % (len(items), params["geo"]))
    return items


# حروف التشكيل والتطويل، وأشكال الألف: بتتشال قبل المقارنة.
_DIACRITICS = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0670\u0640"
_ALEF = "\u0623\u0625\u0622"


def _norm(text):
    """كلمات صغيرة للمقارنة: من غير تشكيل، وبألف واحدة، ومن غير «ال» في الأول."""
    out = []
    for char in str(text or "").lower():
        if char in _DIACRITICS:
            continue
        out.append("ا" if char in _ALEF else char)
    words = []
    for word in "".join(out).split():
        word = "".join(c for c in word if c.isalnum() or c in "ءآأإئؤةى")
        if len(word) > 3 and word.startswith("ال"):
            word = word[2:]
        if word:
            words.append(word)
    return words


def suggest(topics, items=None, geo=DEFAULT_GEO, limit=10, http=None,
            log=print, timeout=TIMEOUT):
    """المواضيع بتاعتنا اللي ليها ترند مطابق: [{topic, trend, traffic}]."""
    wanted = [str(t).strip() for t in (topics or []) if str(t).strip()]
    if not wanted:
        return []
    if items is None:
        items = trending(geo=geo, limit=limit, http=http, log=log, timeout=timeout)
    matches = []
    for topic in wanted:
        needles = _norm(topic)
        if not needles:
            continue
        for item in items:
            haystack = set(_norm(item.get("title", "") + " " + item.get("news_title", "")))
            if all(word in haystack for word in needles):
                matches.append({"topic": topic, "trend": item.get("title", ""),
                                "traffic": item.get("traffic", "")})
                break
    _say(log, "TRENDS: %d من %d موضوع ليه ترند" % (len(matches), len(wanted)))
    return matches


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="ترندات جوجل لبلد")
    parser.add_argument("--geo", default=DEFAULT_GEO)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--topics", default=None,
                        help="مواضيع مفصولة بفاصلة، للمقارنة")
    args = parser.parse_args(argv)
    items = trending(geo=args.geo, limit=args.limit)
    if not items:
        print("مفيش ترندات")
        return 1
    if args.topics:
        topics = [t for t in args.topics.split(",") if t.strip()]
        out = suggest(topics, items=items, log=lambda *a, **k: None)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    for item in items:
        print(json.dumps({k: item[k] for k in ("title", "traffic", "pub_date")},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
