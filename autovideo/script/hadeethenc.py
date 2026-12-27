"""HadeethEnc: حديث بدرجته وتخريجه من API عام، بكاش وفشل مقفول.

موديول مستقل: مفيش أي حاجة هنا بتتنادى من `build.py` ولا من الحارس الشرعي.
التوصيل بمسار البناء قرار لوحده.

- المصدر: https://hadeethenc.com/api/v1 (استخدام تجاري مسموح بشرط عدم الحجب).
- النداء بيرجّع: id وhadeeth وgrade وattribution وreference وغيرهم.
- اللي ناقصه أي واحد من دول بيتشال: الشك معناه إسقاط، مش استثناء.
- أي فشل (شبكة، JSON غلط، رد ناقص، كاش بايظ) = None وسطر لوج واحد. مفيش
  استثناء بيطلع من هنا، عشان اللي بينادي ما يتكسرش لو المصدر وقع.
- الكاش: ~/.cache/autovideo/hadeethenc/<لغة>/<id>.json، وبيتقرا قبل الشبكة.

الاستخدام من الطرفية:
    python -m autovideo.script.hadeethenc --fetch 5907
    python -m autovideo.script.hadeethenc --check 5907 "تعاهدوا هذا القرآن"
"""
import json
import os
import re
import sys

import requests

BASE = "https://hadeethenc.com/api/v1"
SOURCE = "hadeethenc.com"
TIMEOUT = 20
MIN_QUOTE_WORDS = 5

# الحقول اللي من غيرها الحديث مش صالح للاستخدام.
REQUIRED = ("id", "hadeeth", "grade", "attribution", "reference")

_TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_ALEF = re.compile(r"[أإآٱ]")


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def normalize(text):
    """كلمات عربية للمقارنة: من غير تشكيل ولا رموز، وألف واحدة لكل أشكالها."""
    t = _TASHKEEL.sub("", str(text or ""))
    t = _ALEF.sub("ا", t)
    t = t.replace("\u0649", "\u064A").replace("\u0629", "\u0647")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split()).lower()


def cache_dir(cfg=None):
    """مجلد الكاش: متغير البيئة، وإلا ~/.cache/autovideo/hadeethenc."""
    env = (os.environ.get("AV_HADEETHENC_DIR") or "").strip()
    if env:
        return os.path.abspath(env)
    return os.path.join(os.path.expanduser("~"), ".cache", "autovideo", "hadeethenc")


def cache_path(hadith_id, language="ar", directory=None):
    directory = os.path.abspath(directory or cache_dir())
    return os.path.join(directory, str(language or "ar"), "%s.json" % hadith_id)


def record_reason(record):
    """سبب رفض الحديث، أو "" لو صالح: الحقول الأساسية موجودة ونصه فيه كلام."""
    if not isinstance(record, dict):
        return "the record is not an object"
    for field in REQUIRED:
        value = record.get(field)
        if value is None or not str(value).strip():
            return "the record has no %s" % field
    if not normalize(record.get("hadeeth")):
        return "the hadith text is empty after normalisation"
    return ""


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, record):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def fetch(hadith_id, language="ar", http=None, log=print, timeout=TIMEOUT,
          directory=None, save=True):
    """بينزّل الحديث ويتحقق منه ويكتبه في الكاش. None لو أي حاجة مش مظبوطة."""
    http = requests if http is None else http
    url = "%s/hadeeths/one/" % BASE
    params = {"language": str(language or "ar"), "id": str(hadith_id)}
    try:
        resp = http.get(url, params=params, timeout=timeout)
        if getattr(resp, "status_code", 200) >= 400:
            raise ValueError("HTTP %s" % resp.status_code)
        data = resp.json()
    except Exception as e:  # شبكة، مهلة، JSON غلط، أي حاجة
        _say(log, "[hadeethenc] %s: %s - dropped" % (hadith_id, e.__class__.__name__))
        return None
    if not isinstance(data, dict):
        _say(log, "[hadeethenc] %s: the response is not an object - dropped" % hadith_id)
        return None
    why = record_reason(data)
    if why:
        _say(log, "[hadeethenc] %s: %s - dropped" % (hadith_id, why))
        return None
    record = dict(data)
    record["source"] = SOURCE
    record["language"] = str(language or "ar")
    if save and not _write(cache_path(hadith_id, language, directory), record):
        _say(log, "[hadeethenc] %s: could not write the cache (keeping the record)" % hadith_id)
    return record


def load(hadith_id, language="ar", http=None, log=print, timeout=TIMEOUT,
         directory=None, force=False):
    """الكاش الأول، وبعد كده الشبكة. None لو الاتنين فشلوا أو الحديث مش صالح."""
    path = cache_path(hadith_id, language, directory)
    if not force:
        cached = _read(path)
        if cached is not None:
            why = record_reason(cached)
            if not why:
                return cached
            _say(log, "[hadeethenc] %s: the cached copy is not usable (%s) - refetching"
                 % (hadith_id, why))
    return fetch(hadith_id, language, http=http, log=log, timeout=timeout,
                 directory=directory)


def quote_in(record, quote, min_words=MIN_QUOTE_WORDS):
    """الاقتباس موجود في نص الحديث ككلمات متتالية، وبعدد كلمات كافٍ؟"""
    words = normalize(quote).split()
    if len(words) < int(min_words or 0):
        return False
    text = normalize(record.get("hadeeth") if isinstance(record, dict) else "")
    return " ".join(words) in text


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("--fetch", "--check"):
        print(__doc__.strip())
        return 2
    if len(argv) < 2:
        print("usage: --fetch <id> | --check <id> \"<quote>\"")
        return 2
    hadith_id = argv[1]
    record = load(hadith_id)
    if record is None:
        print("nothing usable for %s" % hadith_id)
        return 1
    print("%s | %s | %s" % (record["id"], record["grade"], record["attribution"]))
    print(record["hadeeth"])
    print("reference: %s" % record["reference"])
    if argv[0] == "--check":
        quote = argv[2] if len(argv) > 2 else ""
        ok = quote_in(record, quote)
        print("quote in the hadith: %s" % ("yes" if ok else "no"))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
