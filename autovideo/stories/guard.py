"""حارس شرعي صارم لحلقات «حكايات النور».

القاعدة اللي بيطبّقها:
- أي اقتباس قرآني بين «» أو ﴿﴾ لازم يطابق نص الآية المشار إليها **بالكامل**،
  مش أول كام كلمة منها. لو النص اتفرّع في أي كلمة، الحلقة تتوقف.
- المرجع لازم يكون هو الآية اللي الاقتباس فيها فعلاً: آية قريبة أو معنى
  مصوغ بكلمات تانية = رفض.
- أي لفظ حديث بين «» لازم يكون موجود بالكامل جوه نص حديث مقبول في قايمة
  المشروع، ومصدره مذكور صح.
- الحارس ده فلتر آلي، مش مراجعة شرعية. المراجعة البشرية تفضل شرط للنشر.
"""
import re

from autovideo import config
from autovideo.script import quran_corpus, religious
from autovideo.stories import scriptdoc

_QUOTE_RX = re.compile(r"﴿(.+?)﴾|«(.+?)»|\"(.+?)\"")


def quote_span(sentence):
    """الجزء المقتبس بين «» أو ﴿﴾ أو "", أو "" لو مفيش اقتباس."""
    m = _QUOTE_RX.search(str(sentence or ""))
    if not m:
        return ""
    return (m.group(1) or m.group(2) or m.group(3) or "").strip()


_AYAT_CACHE = {}


def _norm_ayat(corpus):
    """كل آيات المصحف مطبَّعة مرة واحدة (الكلام ده بيتكرر لكل اقتباس)."""
    key = id(corpus)
    if key not in _AYAT_CACHE:
        _AYAT_CACHE[key] = [((sura, aya), " ".join(quran_corpus.plain(text).split()))
                            for (sura, aya), text in (getattr(corpus, "ayat", {}) or {}).items()]
    return _AYAT_CACHE[key]


def _find_verse(span, corpus, min_words=3):
    """(سورة، آية) اللي اللفظ ده موجود فيها بالكامل، أو None."""
    if corpus is None:
        return None
    want = " ".join(quran_corpus.plain(span).split())
    if len(want.split()) < min_words:
        return None
    for key, text in _norm_ayat(corpus):
        if want in text:
            return key
    return None


def _divergence(got, want):
    """أول موضع اختلف فيه الاقتباس عن نص الآية، للتعليق على السبب."""
    for i, w in enumerate(got):
        if i >= len(want) or w != want[i]:
            exp = want[i] if i < len(want) else "نهاية الآية"
            return i + 1, w, exp
    return None


def check_quote(sentence, corpus=None):
    """(نوع، مرجع، سليم؟، السبب) لاقتباس واحد، أو None لو الجملة مش مقتبسة."""
    text = str(sentence or "")
    span = quote_span(text)
    if not span:
        return None
    ref = religious.verse_ref(text)
    if ref:
        sura, aya = ref
        corpus = corpus if corpus is not None else quran_corpus.load()
        if corpus is None:
            return ("verse", "%d:%d" % ref, False, "مفيش نص قرآني مضموم للتحقق من اللفظ")
        ayah = corpus.ayah(sura, aya)
        if not ayah:
            return ("verse", "%d:%d" % ref, False, "السورة %d ملهاش آية %d" % (sura, aya))
        want = quran_corpus.plain(ayah).split()
        got = quran_corpus.plain(span).split()
        if not got:
            return ("verse", "%d:%d" % ref, False, "الاقتباس فاضي بعد التطبيع")
        if " ".join(got) not in " ".join(want):
            d = _divergence(got, want)
            if d:
                i, w, exp = d
                why = "الاقتباس مش مطابق لنص %d:%d: الكلمة %d في الاقتباس «%s» والمصحف «%s»" % (
                    sura, aya, i, w, exp)
            else:
                why = "الاقتباس مش مطابق لنص %d:%d" % (sura, aya)
            return ("verse", "%d:%d" % ref, False, why)
        return ("verse", "%d:%d" % ref, True, "%d كلمة مطابقة بالكامل" % len(got))
    corpus = corpus if corpus is not None else quran_corpus.load()
    found = _find_verse(span, corpus)
    if found:
        return ("verse", "%d:%d" % found, False,
                "اقتباس قرآني بلا مرجع: اللفظ في %d:%d، ولازم يتكتب اسم السورة ورقم الآية" % found)
    ok, why = religious.hadith_ok(text)
    if not ok:
        return ("hadith", "", False, "حديث مش في القايمة المقبولة أو مصدره غلط: %s" % why)
    accepted = religious._load_json(religious.HADITH_FILE) or {}
    entry = accepted.get(why) if isinstance(accepted.get(why), dict) else {}
    full = str(entry.get("text") or "")
    if full:
        got = religious._norm(span)
        if got and got not in religious._norm(full):
            return ("hadith", str(why), False,
                    "اللفظ المقتبس مش جوه نص الحديث المقبول بالكامل (%s)" % why)
    return ("hadith", str(why), True, "مطابق لنص الحديث المقبول")


def audit(lines, cfg=None, log=print):
    """كل السطور: بيرجع قايمة مخالفات (فاضية = سليم) وبيطبع سطر لكل اقتباس."""
    cfg = config.CFG if cfg is None else cfg
    if not religious.enabled(cfg):
        log("GUARD: الحارس مقفول في الإعدادات - مفيش فحص")
        return []
    corpus = quran_corpus.load()
    issues = []
    quotes = exact = 0
    for i, line in enumerate(lines or []):
        res = check_quote(line, corpus)
        if not res:
            continue
        kind, ref, ok, why = res
        quotes += 1
        if ok:
            exact += 1
            log("GUARD QUOTE %d: %s %s - %s" % (i + 1, kind, ref or "-", why))
            continue
        log("GUARD QUOTE %d: %s %s - مرفوض: %s" % (i + 1, kind, ref or "-", why))
        issues.append({"scene": i, "kind": kind, "why": why, "sentence": str(line)})
    log("GUARD VERSES: %d اقتباس، %d مطابق بالكامل، %d مرفوض" % (quotes, exact, quotes - exact))
    return issues
