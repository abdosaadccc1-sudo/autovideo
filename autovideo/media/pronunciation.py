"""قاموس النطق: تصحيحات لكلمات المحرك بينطقها غلط.

المشكلة: edge-tts وAzure بيخمّنوا الحركات، وفيه كلمات عربية بتطلع بنطق
غلط مهما كان التشكيل اللي في النص. التصحيح الوحيد المتاح لينا هو نغيّر
الكتابة اللي بنبعتها للمحرك (مثال: «الأَكْبَر» ← «الأَكْبَر» مش هتنفع،
لكن «إن شاء» ← «إن شَا» ممكن تظبط).

ليه ملف مش كود: الكلمات بتيجي من التشغيل الحقيقي — حد بيسمع الفيديو
ويلاحظ كلمة غلط، فيضيفها في `pronunciation.json` من غير ما يلمس كود.

**القاموس الافتراضي فاضي.** مفيش أي كلمة مزوّدة هنا، والسلوك زي ما هو
بالظبط لحد ما حد يضيف أول كلمة. الاختبارات بتغطي الميكانيكا بس.

النطاق: نص الـTTS فقط. الترجمة المحروقة والنص المعروض على الشاشة
مالهمش علاقة بالملف ده، فالتصحيح مش بيغيّر شكل الفيديو.

**مين يقدر يستخدمه:** السرد العام بس (`video` و`story`). أي عائلة تانية —
قرآن، أذكار، أو نوع مش معروف — القاموس مايشتغلش عليها خالص، والافتراضي
(من غير نوع) هو المنع. ده مش إعداد بيتقفل، ده شرط في الكود.

**حماية النص المقدّس:** القاموس مابيلمسش أي نص فيه قرآن أو حديث. لو النص فيه
قوس قرآني (﴿﴾)، أو علامة وقف عثمانية، أو صيغة إسناد («قال تعالى»، «قال رسول
الله»، «رواه»، «أخرجه») — النص كله بيعدي زي ما هو، حتى الكلمات العادية اللي
معه. الحارس ثابت في الكود ومابيعتمدش على أي بيانات وقت التشغيل، ومينفعش
يتقفل من الإعداد.

الشكل: `{"الكلمة": "اللي يتنطق مكانها", ...}` في جذر المشروع.
المفاتيح بتتقري من غير تشكيل، وبمطابقة الكلمة كاملة (مش جوه كلمة أطول)،
والأطول بيتنفّذ الأول.
"""
import json
import os
import re

from autovideo import config
from autovideo.media.text import strip_tashkeel

LEXICON_FILE = os.path.join(config.BASE, "pronunciation.json")
# العائلات اللي القاموس مسموح فيها: السرد العام بس. قرآن وأذكار لأ، وأي
# عائلة مش معروفة لأ كمان (الافتراضي منع، مش سماح).
ALLOWED_KINDS = ("video", "story", "stories")

MAX_ENTRIES = 500          # سقف: ملف اتخربش أو اتضاف فيه ألف سطر مش قاموس
MAX_KEY = 60               # أطول مفتاح معقول لكلمة أو جملة قصيرة

_AR = "\u0621-\u064A"                      # حروف عربية (فيها ة وى وي)
_DIACRITICS = "\u064B-\u0652\u0670\u0640\u06D6-\u06ED"
_WORD_START = "(?<![%s%s])" % (_AR, _DIACRITICS)
_WORD_END = "(?![%s%s])" % (_AR, _DIACRITICS)

# اختلافات الرسم اللي لازم تتطابق من غير ما نغيّر النص: المفتاح مكتوب
# بألف عادية والنص فيه همزة، أو العكس.
_EQUIV = {"ا": "اأإآٱ", "ي": "يى", "ه": "هة"}

# النص المقدّس: علامات بتتحط على النص الخام (الوقف والمدّ العثماني والأقواس).
PROTECTED_MARKS = re.compile("[\uFD3E\uFD3F\u06D6-\u06ED]")
# وصيغ الإسناد، بتتقري من غير تشكيل عشان «قَالَ تَعَالَى» تتقري زي «قال تعالى».
PROTECTED_PHRASES = re.compile(
    "قال\\s+تعالى|قال\\s+الله|قال\\s+رسول\\s+الله|قال\\s+النبي"
    "|رواه\\s|أخرجه\\s|متفق\\s+عليه")

_CACHE = {}
_COMPILED = {}


def _letter_part(ch):
    if ch.isspace():
        return r"\s+"
    if ch in _EQUIV:
        return "[%s][%s]*" % (_EQUIV[ch], _DIACRITICS)
    return "%s[%s]*" % (re.escape(ch), _DIACRITICS)


def pattern(key):
    """نمط مطابقة للمفتاح: كلمة كاملة، بتحتمل التشكيل واختلافات الرسم."""
    body = "".join(_letter_part(ch) for ch in strip_tashkeel(str(key)))
    return re.compile(_WORD_START + body + _WORD_END)


def load(path=None):
    """القاموس من الملف. ملف ناقص أو تالف = قاموس فاضي، مش استثناء."""
    path = path or LEXICON_FILE
    try:
        st = os.stat(path)
    except OSError:
        return {}
    cache_key = (path, st.st_mtime_ns, st.st_size)
    if cache_key in _CACHE:
        return _CACHE[cache_key]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print("pronunciation.json ignored: %s" % repr(e)[:100])
        data = {}
    out = {}
    if isinstance(data, dict):
        for k, v in list(data.items())[:MAX_ENTRIES]:
            if not isinstance(k, str) or not isinstance(v, str):
                continue                       # القاموس نص -> نص، غير كده يتخطى
            k = k.strip()
            v = v.strip()
            if not k or not v or k == v or len(k) > MAX_KEY:
                continue
            if not re.search("[%s]" % _AR, k):
                continue
            out[k] = v
    if len(_CACHE) > 4:
        _CACHE.clear()
    _CACHE[cache_key] = out
    return out


def family(kind):
    """عائلة المحتوى من مفتاح السلوت: "adhkar@05:30" -> "adhkar"."""
    return str(kind or "").split("@")[0].strip().lower()


def allowed(kind):
    """القاموس مسموح للنوع ده؟ المجهول = لأ."""
    return family(kind) in ALLOWED_KINDS


def protected(text):
    """النص فيه قرآن أو حديث؟ ساعتها القاموس مايشتغلش عليه خالص."""
    t = str(text or "")
    if not t:
        return False
    if PROTECTED_MARKS.search(t):
        return True
    return bool(PROTECTED_PHRASES.search(strip_tashkeel(t)))


def _compile(entries):
    """نمط واحد لكل القاموس، بدائل مرتبة من الأطول للأقصر.

    ليه نمط واحد مش لوب: لو صحّحنا كلمة وبعدها شغّلنا مفتاح أقصر بيخصها،
    التصحيح بيتصحح تاني («صلى الله عليه وسلم» ← «...» ← «صَلَّى ...»).
    التطبيق في مرة واحدة بيخلي أطول مفتاح هو اللي بيكسب، زي ما هو مكتوب.
    """
    keys = sorted(entries, key=lambda k: -len(strip_tashkeel(k)))
    # المفتاح بيدخل القيمة كمان: نفس الكلمة بنطق مختلف لازم تتعاد تركيبتها
    cache_key = tuple((k, entries[k]) for k in keys)
    if cache_key in _COMPILED:
        return _COMPILED[cache_key]
    parts = []
    for i, k in enumerate(keys):
        body = "".join(_letter_part(ch) for ch in strip_tashkeel(k))
        parts.append("(?P<g%d>%s)" % (i, body))
    rx = re.compile(_WORD_START + "(?:" + "|".join(parts) + ")" + _WORD_END)
    out = (rx, [entries[k] for k in keys])
    if len(_COMPILED) > 4:
        _COMPILED.clear()
    _COMPILED[cache_key] = out
    return out


def apply(text, entries=None, path=None, kind=None):
    """النص بعد تصحيحات القاموس. مفيش قاموس أو نوع غير مسموح = النص زي ما هو."""
    t = str(text or "")
    if not t:
        return t
    if not allowed(kind):
        return t
    if protected(t):
        return t
    entries = load(path) if entries is None else entries
    if not entries:
        return t
    try:
        rx, reps = _compile(entries)
        return rx.sub(lambda m: reps[int(m.lastgroup[1:])], t)
    except Exception as e:
        print("pronunciation lexicon skipped: %s" % repr(e)[:100])
        return t
