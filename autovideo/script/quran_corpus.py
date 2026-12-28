"""نص القرآن العثماني وفهرس السور: تنزيل مرة واحدة، تحقّق بالهاش، وكاش.

الحارس الشرعي بيستخدم الملفين دول عشان يتأكد إن الآية المنقولة فعلًا في السورة
والآية اللي اتقالت. التنزيل بيحصل مرة واحدة في التشغيل، والنتيجة بتتحفظ في كاش
خارج المستودع (مش بيتعملها commit ولا بتتمسح مع work).

أي فشل - شبكة، هاش مش مطابق، عدّ آيات غلط، سورة مش موجودة - معناه "مفيش نص"،
والفحص بيرجع للسلوك القديم (fail-closed) بسطر واحد في اللوج، مش استثناء.
"""
import hashlib
import os
import re

import requests

from autovideo import config

TEXT_URL = ("https://tanzil.net/pub/download/index.php?marks=false&sajdah=false"
            "&alif=false&quranType=uthmani&outType=txt-2&agree=true")
TEXT_SHA256 = "18c719bb3ba26d32ef457f40dad77cd28c4c5a34156833e26a8e5fcfdd246fb1"
INDEX_URL = "https://tanzil.net/res/text/metadata/quran-data.xml"
INDEX_SHA256 = "8867c1d88191472adec9db694b3cd9f135b1a2ef580574d32cf888dcb22c5c7a"

TEXT_FILE = "quran-uthmani.txt"
INDEX_FILE = "quran-data.xml"

# عدد آيات المصحف، وأول آية، وبداية آية الكرسي: الفحص الذاتي بعد التحميل.
AYA_COUNT = 6236
BASMALA = "بسم الله الرحمن الرحيم"
KURSI_OPENING = "الله لا إله إلا هو الحي"

TIMEOUT = 60
_CORPUS = None
_TRIED = False


def _norm(text):
    """نص عربي بسيط للمقارنة: من غير تشكيل ولا رموز ولا فروق رسم."""
    t = str(text or "")
    t = re.sub(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]", "", t)
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = re.sub(r"[ىي]", "ي", t)
    t = re.sub(r"ة", "ه", t)
    t = re.sub(r"[^\w\s]|_", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def plain(text):
    """الشكل اللي بيتقارن بيه: من غير تشكيل ولا رموز."""
    return _norm(text)


def plain_forms(text):
    """كلمات النص، ولكل كلمة الشكلين اللي بتتقارن بيهم.

    النص العثماني بيكتب ألف المد خنجرية (ٰ U+0670) في كلمات كتير: «أَعْطَيْنَٰكَ»،
    «ٱلْعَٰلَمِينَ»، «ٱلصَّلَوٰةَ». الإملاء العادي بيكتبها ألف في كلمات («أعطيناك»،
    «العالمين»، «الصلاة») وما بيكتبهاش خالص في كلمات تانية («هذا»، «ذلك»،
    «الرحمن»). _norm بتشيلها، فكانت الكلمات اللي الإملاء بيكتب فيها ألف بترسب
    في الفحص وهي صح. فكل كلمة ليها شكلين: من غير الألف الخنجرية، وبألف كاملة
    (و«وٰ» بتتحوّل ألف، زي «الصلوة» ← «الصلاة»). الاختيار لكل كلمة لوحدها،
    لأن السكربت بيكتب «ذلك الكتاب»: أول كلمة بالشكل الأول وتانية بالشكل التاني.
    """
    out = []
    for word in str(text or "").split():
        first = _norm(word)
        second = _norm(word.replace("\u0648\u0670", "ا").replace("\u0670", "ا"))
        forms = [first] if first else []
        if second and second not in forms:
            forms.append(second)
        if forms:
            out.append(tuple(forms))
    return out


def quote_in_ayah(ayah_text, quote_words):
    """الاقتباس كله موجود جوه الآية ككلمات متتالية، بأي شكل من شكلين الكلمة."""
    words = list(quote_words or [])
    if not words:
        return False
    forms = plain_forms(ayah_text)
    n = len(words)
    for start in range(len(forms) - n + 1):
        if all(words[i] in forms[start + i] for i in range(n)):
            return True
    return False


def cache_dir(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    d = str((cfg or {}).get("quran_corpus_dir") or "").strip()
    if d:
        return d
    return os.path.join(os.path.expanduser("~"), ".cache", "autovideo", "quran")


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read_cached(path, want):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if _sha256(data) != want:
        return None
    return data


def _fetch(url, want, path, http=requests):
    """من الكاش لو الهاش مطابق، وإلا تنزيل جديد وتحقق."""
    data = _read_cached(path, want)
    if data is not None:
        return data
    r = http.get(url, timeout=TIMEOUT)
    status = getattr(r, "status_code", 200)
    if status != 200:
        raise IOError("HTTP %s from %s" % (status, url))
    data = r.content if isinstance(getattr(r, "content", None), bytes) else \
        str(getattr(r, "text", "")).encode("utf-8")
    got = _sha256(data)
    if got != want:
        raise IOError("sha256 mismatch for %s (got %s)" % (url, got[:16]))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except OSError:
        pass          # الكاش مش إلزامي: النص في الإيد خلاص
    return data


def _strip_basmala(sura, aya, text):
    """البسملة الملزوقة في أول آية: ملف Tanzil بيحطها جوّه الآية 1 من كل سورة.

    النتيجة إن الحارس كان بيقارن اقتباس «إنا أعطيناك الكوثر» بنص الآية اللي
    بيبدأ بـ«بسم الله»، فيرفض اقتباسًا صحيحًا لأول آية في أي سورة. بنفصلها
    هنا مرة واحدة، زي ما `corpus.load_quran` بيعمل:
      * الفاتحة ١:١ هي البسملة نفسها، فبتفضل زي ما هي.
      * التوبة مالهاش بسملة أصلًا، فمفيش حاجة تتشال.
      * ٢:١ و١٠٨:١ وأمثالها: بيتشال منها أول أربع كلمات بس لو هما البسملة.
    """
    if aya != 1 or sura == 1:
        return text
    words = str(text or "").split()
    if len(words) <= 4:
        return text
    if _norm(" ".join(words[:4])) != _norm(BASMALA):
        return text
    return " ".join(words[4:])


def _parse_text(data):
    """{ (سورة، آية): نص } من ملف Tanzil بصيغة سورة|آية|نص."""
    ayat = {}
    for line in data.decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        try:
            sura, aya = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        ayat[(sura, aya)] = _strip_basmala(sura, aya, parts[2].strip())
    return ayat


def _parse_index(data):
    """{ رقم السورة: {"name": الاسم، "ayas": العدد} } من quran-data.xml."""
    text = data.decode("utf-8", "replace")
    suras = {}
    for m in re.finditer(r"<sura\s([^/>]+)/?>", text):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        try:
            idx = int(attrs["index"])
        except (KeyError, ValueError):
            continue
        suras[idx] = {"name": attrs.get("name", ""),
                      "ayas": int(attrs.get("ayas") or 0)}
    return suras


class Corpus(object):
    """نص الآيات وفهرس السور، مع بحث بالاسم وبالرقم."""

    def __init__(self, ayat, suras):
        self.ayat = ayat
        self.suras = suras
        self.by_name = {}
        for idx, info in suras.items():
            self.by_name[_norm(info.get("name"))] = idx

    def ayah(self, sura, aya):
        return self.ayat.get((int(sura), int(aya)))

    def sura_number(self, name):
        """رقم السورة من اسمها العربي، أو None."""
        key = _norm(name)
        if key in self.by_name:
            return self.by_name[key]
        for k, idx in self.by_name.items():
            if k and (key.endswith(k) or k.endswith(key)):
                return idx
        return None

    def has_text(self, text, sura, aya, head=12):
        """الاقتباس ده موجود في الآية دي؟ (أول ١٢ حرف بعد التجريد)."""
        a = self.ayah(sura, aya)
        if not a:
            return False
        quote = _norm(text)
        if len(quote) < 6:
            return False
        return quote[:head] in _norm(a) or _norm(a)[:head] in quote


def _self_test(ayat, suras):
    """بيرجع سبب الرفض، أو "" لو النص سليم."""
    if len(ayat) != AYA_COUNT:
        return "ayah count %d != %d" % (len(ayat), AYA_COUNT)
    if len(suras) != 114:
        return "sura count %d != 114" % len(suras)
    first = _norm(ayat.get((1, 1), ""))
    if _norm(BASMALA) not in first:
        return "1:1 is not the basmala line"
    kursi = _norm(ayat.get((2, 255), ""))
    if not kursi.startswith(_norm(KURSI_OPENING)):
        return "2:255 does not open as expected"
    return ""


def load(cfg=None, http=requests, log=print, force=False):
    """Corpus جاهز، أو None لو مفيش نص موثوق. النتيجة بتتكاش في الموديول."""
    global _CORPUS, _TRIED
    if _CORPUS is not None and not force:
        return _CORPUS
    if _TRIED and not force:
        return None
    _TRIED = True
    d = cache_dir(cfg)
    try:
        text = _fetch(TEXT_URL, TEXT_SHA256, os.path.join(d, TEXT_FILE), http)
        index = _fetch(INDEX_URL, INDEX_SHA256, os.path.join(d, INDEX_FILE), http)
    except Exception as e:
        _say(log, "QURAN CORPUS: unavailable (%s) - the verse check stays "
             "fail-closed" % (repr(e)[:120],))
        return None
    try:
        ayat = _parse_text(text)
        suras = _parse_index(index)
    except Exception as e:
        _say(log, "QURAN CORPUS: unreadable (%s) - the verse check stays "
             "fail-closed" % (repr(e)[:120],))
        return None
    why = _self_test(ayat, suras)
    if why:
        _say(log, "QURAN CORPUS: refused (%s) - the verse check stays "
             "fail-closed" % why)
        return None
    _CORPUS = Corpus(ayat, suras)
    _say(log, "QURAN CORPUS: %d ayahs in %d suras, sha256 verified"
         % (len(ayat), len(suras)))
    return _CORPUS


def set_corpus(corpus):
    """للتجربة: نص جاهز بدل التنزيل."""
    global _CORPUS, _TRIED
    _CORPUS = corpus
    _TRIED = corpus is not None


def reset():
    """بداية تشغيل/اختبار: هنحاول التحميل تاني."""
    global _CORPUS, _TRIED
    _CORPUS = None
    _TRIED = False
