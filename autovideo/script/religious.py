"""حارس الدقة الشرعية: القواعد في مكان واحد، وتطبيقها على السيناريو.

كل قواعد المحتوى الديني هنا. لو عايز توقفها، حط في config.json:
    "religious_guard": false
وساعتها القواعد ما بتتضافش للبرومبت وما بتتطبقش على السيناريو.

القواعد:
1. مفيش حديث مختلق، ومفيش نسبة حديث غير مشهور للنبي ﷺ.
2. مفيش فتوى ولا حكم في مسألة خلافية.
3. مفيش كلام في الغيب إلا بنص قرآني أو حديث صحيح مشهور.
4. أي حديث بيتنقل لازم يتذكر مصدره، وأي آية بتتذكر بالسورة والآية.
5. لو الحديث مش متأكد من صحته، يتشال خالص بدل ما يتكتب بصيغة متشككة.

الكشف بيعتمد على بنية النقل، مش على وجود كلمة: «مسلم» و«أحمد» و«صحيح» كلمات
عادية في أي نص، وكانت بتعدّي أي حديث من غير مصدر. القاعدة الحالية:
- جملة فيها فعل نقل (قال/روى/كان/أمر/نهى...) وفيها ذكر للنبي أو ﷺ = نقل،
  سواء جه بعده نقطتين أو «إن» أو كمل على طول.
- أو جملة بتستشهد بحديث بصيغته (في الحديث: / الحديث أن / روى فلان).
- أو جملة فيها «قال تعالى» أو «﴿» = نقل آية.
والنقل ده محتاج مصدر بصيغة مصدر حقيقية: «رواه البخاري»، «صحيح مسلم»،
«متفق عليه»، «سنن الترمذي»، «مسند أحمد»، أو «سورة كذا» + رقم الآية.
الكلمة لوحدها مش مصدر: «المسلم أخو المسلم» مش استشهاد، و«صحيح أن الماء يغلي»
مش مصدر.
"""
import json
import os
import re

from autovideo import config, errors
from autovideo.errors import PermanentError
from autovideo.script import corpus
from autovideo.script import quran_corpus

RULES = (
    "قواعد الدقة الشرعية (إلزامية، وتقدّم على أي تعليمات تانية في الشكل):\n"
    "1) لا تختلق حديثا ولا تنسب حديثا غير مشهور إلى النبي ﷺ.\n"
    "2) لا تفتِ ولا تحكم في مسألة خلافية بين أهل العلم؛ لو لازم تذكرها، "
    "قل إن فيها خلافا من غير ترجيح.\n"
    "3) لا تتكلم في الغيب إلا بما ورد صريحا في القرآن أو في حديث صحيح مشهور.\n"
    "4) أي حديث تنقله اذكر مصدره (البخاري، مسلم، الترمذي، أبو داود، النسائي، "
    "ابن ماجه، أحمد، الموطأ، متفق عليه)، وأي آية اذكر اسم السورة ورقم الآية.\n"
    "5) لو مش متأكد من صحة حديث فاتركه ولا تذكره بصيغة متشككة.\n"
    "6) لا تنسب قولا لصحابي أو عالم بدون مصدر."
)

# ---------- المرجع: فهرس القرآن ----------
# عدد آيات كل سورة بالترتيب المصحفي (رواية حفص: 6236 آية). المرجع ده هو اللي
# بيخلّي «البقرة 999» تتنرفض قبل أي حكم على النص: الرقم لازم يقع جوه السورة.
SURAH_AYAT = (
    7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111, 43, 52, 99, 128,
    111, 110, 98, 135, 112, 78, 118, 64, 77, 227, 93, 88, 69, 60, 34, 30, 73,
    54, 45, 83, 182, 88, 75, 85, 54, 53, 89, 59, 37, 35, 38, 29, 18, 45, 60,
    49, 62, 55, 78, 96, 29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30, 52, 52, 44,
    28, 28, 20, 56, 40, 31, 50, 40, 46, 42, 29, 19, 36, 25, 22, 17, 19, 26, 30,
    20, 15, 21, 11, 8, 8, 19, 5, 8, 8, 11, 11, 8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4,
    5, 6)

# أسماء السور اللي بتتذكر فعلاً في النصوص، بالشكل اللي بيتكتب في الجملة.
# الاسم اللي مش هنا = مرجع مش متحقق، والمشهد بيتشال (مش بيتعدى).
SURAH_NAMES = {
    "الفاتحة": 1, "البقرة": 2, "آل عمران": 3, "ال عمران": 3, "النساء": 4,
    "المائدة": 5, "الأنعام": 6, "الانعام": 6, "الأعراف": 7, "الاعراف": 7,
    "الأنفال": 8, "التوبة": 9, "يونس": 10, "هود": 11, "يوسف": 12, "الرعد": 13,
    "إبراهيم": 14, "ابراهيم": 14, "الحجر": 15, "النحل": 16, "الإسراء": 17,
    "الاسراء": 17, "الكهف": 18, "مريم": 19, "طه": 20, "الأنبياء": 21,
    "الانبياء": 21, "الحج": 22, "المؤمنون": 23, "النور": 24, "الفرقان": 25,
    "الشعراء": 26, "النمل": 27, "القصص": 28, "العنكبوت": 29, "الروم": 30,
    "لقمان": 31, "السجدة": 32, "الأحزاب": 33, "الاحزاب": 33, "سبأ": 34,
    "فاطر": 35, "يس": 36, "الصافات": 37, "ص": 38, "الزمر": 39, "غافر": 40,
    "فصلت": 41, "الشورى": 42, "الزخرف": 43, "الدخان": 44, "الجاثية": 45,
    "الأحقاف": 46, "الاحقاف": 46, "محمد": 47, "الفتح": 48, "الحجرات": 49,
    "ق": 50, "الذاريات": 51, "الطور": 52, "النجم": 53, "القمر": 54,
    "الرحمن": 55, "الواقعة": 56, "الحديد": 57, "المجادلة": 58, "الحشر": 59,
    "الممتحنة": 60, "الصف": 61, "الجمعة": 62, "المنافقون": 63, "التغابن": 64,
    "الطلاق": 65, "التحريم": 66, "الملك": 67, "القلم": 68, "الحاقة": 69,
    "المعارج": 70, "نوح": 71, "الجن": 72, "المزمل": 73, "المدثر": 74,
    "القيامة": 75, "الإنسان": 76, "الانسان": 76, "المرسلات": 77, "النبأ": 78,
    "النازعات": 79, "عبس": 80, "التكوير": 81, "الانفطار": 82, "المطففين": 83,
    "الانشقاق": 84, "البروج": 85, "الطارق": 86, "الأعلى": 87, "الاعلى": 87,
    "الغاشية": 88, "الفجر": 89, "البلد": 90, "الشمس": 91, "الليل": 92,
    "الضحى": 93, "الشرح": 94, "التين": 95, "العلق": 96, "القدر": 97,
    "البينة": 98, "الزلزلة": 99, "العاديات": 100, "القارعة": 101,
    "التكاثر": 102, "العصر": 103, "الهمزة": 104, "الفيل": 105, "قريش": 106,
    "الماعون": 107, "الكوثر": 108, "الكافرون": 109, "النصر": 110,
    "المسد": 111, "الإخلاص": 112, "الاخلاص": 112, "الفلق": 113, "الناس": 114,
}

# ملف نص القرآن اللي بيتحقق منه لفظ الآية. مش موجود = اللفظ مش متحقق،
# والمشهد بيتشال (قاعدة الحارس: الشك معناه إسقاط، مش تعدية).
# الملفات دي بتتقري من مكان الموديول نفسه، مش من config.BASE: التشغيل
# والاختبارات بيغيّروا BASE، والنصوص المرجعية جزء من الكود مش من الحالة.
_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "data")
QURAN_TEXT_FILE = os.path.join(_DATA_DIR, "quran_text.json")
# الأحاديث المقبولة: نص الحديث + مصدره. اللي مش هنا بيتشال، حتى لو مكتوب
# معاه «رواه البخاري» - الصيغة لوحدها مش دليل إن الحديث موجود.
HADITH_FILE = os.path.join(_DATA_DIR, "hadith_ok.json")


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _norm(text):
    """تطبيع بسيط للمقارنة: شيل التشكيل والعلامات وبسّط المسافات."""
    t = str(text or "")
    t = re.sub(r"[\u064B-\u0652\u0670\u06D6-\u06ED]", "", t)
    t = re.sub(r"[إأآا]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split()).lower()


def verse_ref(sentence):
    """(رقم السورة، رقم الآية) من الجملة، أو None لو مفيش مرجع مفهوم."""
    text = str(sentence or "")
    for name, idx in sorted(SURAH_NAMES.items(), key=lambda kv: -len(kv[0])):
        # الاسم القصير (حرف أو حرفين، زي «ص» و«ق») بيتلاقى جوه أي كلمة فيها
        # الحرف ده، فلازم يتسبق بكلمة «سورة» عشان يبقى مرجع.
        needle = ("سورة " + name) if len(name) <= 3 else name
        if needle in text:
            tail = text.split(needle, 1)[1]
            m = re.search(r"[^\d٠-٩]{0,12}([\d٠-٩]{1,3})", tail)
            if m:
                num = int(m.group(1).translate(_AR_DIGITS))
                return idx, num
    return None


_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def verse_ref_ok(sentence):
    """(سليم؟، السبب). المرجع لازم يكون سورة معروفة ورقم جوه حدودها."""
    ref = verse_ref(sentence)
    if not ref:
        return False, "no readable surah/ayah reference"
    sura, aya = ref
    if not (1 <= aya <= SURAH_AYAT[sura - 1]):
        return False, "ayah %d is outside surah %d (it has %d)" % (
            aya, sura, SURAH_AYAT[sura - 1])
    return True, "surah %d ayah %d" % (sura, aya)


def verse_mismatch(sentence, corpus=None):
    """سبب إن الاقتباس مش مطابق للآية اللي في المصحف، أو "" لو مطابق أو مفيش نص.

    من غير نص موثوق بترجع "": الرفض في الحالة دي مسؤولية verse_wording_ok
    (fail-closed)، والدالة دي بتتكلم بس لما يكون معانا نص نحكم بيه.
    """
    corpus = corpus if corpus is not None else quran_corpus.load()
    if corpus is None:
        return ""
    ref = verse_ref(sentence)
    if not ref:
        return ""
    sura, aya = ref
    if not corpus.ayah(sura, aya):
        return "السورة %d ملهاش آية %d" % (sura, aya)
    # القاعدة كلها: الاقتباس كله لازم يكون جوه نص الآية. مفيش «أول خمس كلمات
    # متتالية كفاية» - الطريقة دي عدّت اقتباس محرّف في سورة القلم ١٧.
    # التطبيع هنا بتاع الكوربس نفسه: هو اللي بيشيل ٱ والرموز العثمانية،
    # ولو طبّعنا بتطبيع تاني الكلمات مش هتتقابل.
    ayah_text = corpus.ayah(sura, aya) or ""
    ayah_words = quran_corpus.plain(ayah_text).split()
    got = _quote_words(sentence)
    if not got:
        return "الاقتباس فاضي بعد التطبيع"
    joined = " ".join(got)
    if joined in " ".join(ayah_words):
        return ""
    # الألف الخنجرية (ٰ): الكلمة نفسها بتتكتب في الإملاء العادي بألف كاملة
    # («أعطيناك») أو من غير ألف («ذلك»)، والاختيار لكل كلمة لوحدها.
    try:
        if quran_corpus.quote_in_ayah(ayah_text, got):
            return ""
    except Exception:
        pass
    i, word, expected = _divergence(got, ayah_words)
    return ("الاقتباس مش مطابق لنص %d:%d: الكلمة %d في الاقتباس «%s» والمصحف «%s» | السطر: %s"
            % (sura, aya, i, word, expected, _quote_line(sentence)))


def _quote_words(sentence):
    """كلمات الاقتباس في الجملة، من غير اسم السورة ورقم الآية."""
    text = str(sentence or "")
    m = _QUOTE_SPAN_RX.search(text)
    if m:
        # «» و﴿﴾ و"" كلهم في نفس التعبير بس كل واحد في مجموعة مختلفة؛
        # group(1) لوحدها كانت بترجع None لكل اقتباس بـ«» فيبقى الاقتباس «فاضي».
        text = m.group(1) or m.group(2) or m.group(3) or text
    return quran_corpus.plain(text).split()


_QUOTE_SPAN_RX = re.compile(r"﴿(.+?)﴾|«(.+?)»|\"(.+?)\"")


def _divergence(got, want):
    """أول موضع اختلف: (رقم الكلمة، اللي في الاقتباس، اللي في المصحف)."""
    for i, w in enumerate(got):
        if i >= len(want) or w != want[i]:
            return i + 1, w, (want[i] if i < len(want) else "نهاية الآية")
    return len(got), "", "نهاية الآية"


def _quote_line(sentence):
    """السطر اللي فيه الاقتباس، مختصر - عشان الرفض يقول مكانه بالظبط."""
    return " ".join(str(sentence or "").split())[:160]


def verse_wording_ok(sentence):
    """اللفظ مطابق لنص الآية اللي عندنا؟ (كوربس متحقّق بالهاش، ولو مش متاح = لأ)."""
    corpus = quran_corpus.load()
    if corpus is None:
        return False, "no Quran text bundled to check the wording against"
    ref = verse_ref(sentence)
    if not ref:
        return False, "no readable surah/ayah reference"
    why = verse_mismatch(sentence, corpus)
    if why:
        return False, why
    return True, "wording matches %d:%d" % ref


def hadith_ok(sentence):
    """الحديث ده من النصوص اللي قبلناها، ومعاه مصدره؟"""
    # corpus.load_hadith بيتحقق من كل مدخل (مجموعة، رقم، نص، عبارة، مصدر)
    # وبيرمي الناقص. ملف hadith_ok.json مكتوب فيه إنه بيتقرا من هنا،
    # فالقراءة القديمة كانت بتقبل مدخل ناقص من غير ما تتحقق.
    accepted = corpus.load_hadith(HADITH_FILE)
    if not accepted:
        return False, "no accepted-hadith list bundled"
    norm = _norm(sentence)
    for key, entry in accepted.items():
        if not isinstance(entry, dict):
            continue
        # "match" هي العبارة المميزة اللي بنتعرف بيها على الحديث في الجملة،
        # و"text" هو نص الحديث الكامل اللي بنقبله، و"source" مصدره.
        phrase = entry.get("match") or ""
        if not (phrase and _norm(phrase) and _norm(phrase) in norm):
            continue
        # لو السكربت سمّى مجموعة، لازم تكون هي نفسها مجموعة الحديث ده:
        # عبارة من مسلم مكتوب معاها «رواه الترمذي» مش حديث الترمذي.
        named = _named_collection(sentence)
        collection = _norm(entry.get("collection") or "")
        if named and collection and named not in collection:
            continue
        return True, key
    return False, "not in the accepted-hadith list"


_COLLECTIONS = {
    "البخاري": "البخاري", "بخاري": "البخاري",
    "مسلم": "مسلم",
    "الترمذي": "الترمذي", "ترمذي": "الترمذي",
    "أبو داود": "أبو داود", "ابو داود": "أبو داود", "داود": "أبو داود",
    "النسائي": "النسائي", "نسائي": "النسائي",
    "ابن ماجه": "ابن ماجه", "ماجه": "ابن ماجه",
    "أحمد": "أحمد", "الدارمي": "الدارمي", "مالك": "مالك",
}


def _named_collection(sentence):
    """اسم المجموعة اللي السكربت سمّاها، مطبَّع، أو "" لو مسمّاش."""
    norm = _norm(sentence)
    for needle, canon in sorted(_COLLECTIONS.items(), key=lambda kv: -len(kv[0])):
        if _norm(needle) in norm:
            return _norm(canon)
    return ""


# ---------- بنية النقل ----------
# ذكر النبي ﷺ بأي صيغة شائعة.
_PROPHET = (r"(?:رسول\s+الله|النبي(?:\s+ﷺ)?|النبي\s+محمد|ﷺ|"
            r"صلى\s+الله\s+عليه\s+وسلم|الرسول\s+الكريم)")
# إطار النقل: فعل قول/رواية، أو صيغة استشهاد صريحة.
# «أخرجه/نقل/ذكر» لوحدها مش إطار: «أخرجه للناس» كلام عن كتاب، مش نسبة حديث.
_REPORT = (r"(?:قال|قالت|يقول|تقول|روى|يروي|رُوي|روت|حدث|يحدث|"
           r"كان|كانت|أمر|نهى|أوصى|علّم|دعا)")
_COLLECTOR = (r"(?:ال)?(?:بخاري|مسلم|الترمذي|أبو\s*داود|أبوداود|النسائي|"
              r"ابن\s*ماجه|أحمد|مالك|الدارمي|الحاكم|الطيالسي)")
_BOOK = r"(?:صحيح|سنن|مسند|موطأ|جامع)"

# نقل حديث أو أثر: فعل نقل + ذكر النبي، أو صيغة استشهاد بحديث.
QUOTE_PATTERNS = (
    _REPORT + r"[^.؟!]{0,45}" + _PROPHET,
    _PROPHET + r"[^.؟!]{0,25}(?:قال|يقول|أمر|نهى|أوصى|علّم|دعا)",
    r"الحديث\s*[:«\"]",
    r"الحديث[^.؟!]{0,15}(?:أن|عن)\s",
    r"حديث[^.؟!]{0,10}(?:أن|عن)\s",
    # أفعال نقل كانت بتعدّي من غير تحقق: «ثبت في»، «ورد في»، «جاء في».
    r"(?:ثبت|ثبتت|ورد|وردت|جاء|جاءت|ذُكر|ذكر)\s+(?:في|عن)\s",
)
# مصدر حديث حقيقي: صيغة إسناد، مش كلمة.
SOURCE_PATTERNS = (
    r"(?:رواه|رواهُ|روى|يروي|أخرجه|أخرجهُ|أخرج|عند|في)\s+" + _COLLECTOR,
    _BOOK + r"\s+" + _COLLECTOR,
    r"متفق\s+عليه",
    _COLLECTOR + r"\s+و" + _COLLECTOR,
)
# نقل آية، وشرطها: اسم سورة + رقم.
VERSE_PATTERNS = (
    r"قال\s+تعالى", r"يقول\s+الله", r"قوله\s+تعالى", r"﴿", r"﴾",
)
SURA_RX = r"سورة\s+[^\s،.:؛]{2,}"
DIGIT_RX = r"[\d٠-٩]"
RULING_PATTERNS = (
    r"\bيجوز\b", r"\bلا\s+يجوز\b", r"\bيحرم\b", r"\bحرام\b", r"\bحلال\b",
    r"\bفتوى\b", r"\bالحكم\s+الشرعي\b", r"\bالمذهب\s+ال(?:حنفي|مالكي|شافعي|حنبلي)\b",
    # صيغ جزم كانت بتعدّي: الحكم قاطع من غير مصدر (٣٠ ديسمبر).
    r"\bبلا\s+شك\b", r"\bبلا\s+تردد\b", r"\bتمام[اً]?\b",
    r"\bالقاعدة\s+الفقهية\b", r"\bالحكم\b",
)
# نسبة لصحابي أو تابعي بدون إسناد: «رُوِيَ عَنْ أَبِي هُرَيْرَةَ…»، «عن عائشة…».
_COMPANION = (r"(?:ابي\s+هريره|ابو\s+هريره|هريره|عايشه|ابن\s+عباس|ابن\s+عمر|"
              r"عمر\s+بن\s+الخطاب|علي\s+بن\s+ابي\s+طالب|انس\s+بن\s+مالك|"
              r"ابن\s+مسعود|ابي\s+بكر|ابو\s+بكر|زيد\s+بن\s+ثابت|"
              r"ابي\s+ذر|ابو\s+ذر|معاذ\s+بن\s+جبل|سلمان\s+الفارسي|"
              r"ابن\s+الزبير|جابر\s+بن\s+عبد\s+الله|ابي\s+سعيد\s+الخدري)")
ATTRIBUTION_PATTERNS = (
    # مكتوبة بالشكل المطبَّع (بدون تشكيل ولا همزات) لأن _matches بيطابق النسخة دي كمان.
    r"(?:روي|يروي|نقل|ثبت|ورد|جاء|ذکر|ذكر)\s+عن\s+" + _COMPANION,
    r"عن\s+" + _COMPANION + r"[^.؟!]{0,20}(?:قال|قالت|انه|انها|رضي الله)",
)
# أسماء بتتقال في الكلام العادي، وبقت منسوبة للمصادر غلط في النسخة القديمة.
SOURCE_MARKERS = ("البخاري", "مسلم", "الترمذي", "أبو داود", "أبوداود", "النسائي",
                  "ابن ماجه", "أحمد", "الموطأ", "متفق عليه", "صحيح")

_SPLIT = re.compile(r"(?<=[.!؟?])\s+")
_QUOTE_RX = [re.compile(p) for p in QUOTE_PATTERNS]
_SOURCE_RX = [re.compile(p) for p in SOURCE_PATTERNS]
_VERSE_RX = [re.compile(p) for p in VERSE_PATTERNS]
_SURA_RX = re.compile(SURA_RX)
_DIGIT_RX = re.compile(DIGIT_RX)
_RULING_RX = [re.compile(p) for p in RULING_PATTERNS]
_ATTRIBUTION_RX = [re.compile(p) for p in ATTRIBUTION_PATTERNS]


def _matches(rxs, sentence):
    """True لو أي نمط طابق الجملة، بالشكل اللي هو أو بعد شيل التشكيل.

    النص بيتكتب مشكولاً (قاعدة الكتابة)، فالأنماط المكتوبة بدون تشكيل
    (النسبة والجزم) لازم تتطابق مع النسخة المطبَّعة كمان.
    """
    for rx in rxs:
        if rx.search(sentence) or rx.search(_norm(sentence)):
            return True
    return False


def enabled(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    return bool(cfg.get("religious_guard", True))


def prompt_block(cfg=None):
    """النص اللي بيتضاف لبرومبت كتابة السيناريو، أو فاضي لو الحارس مقفول."""
    return RULES if enabled(cfg) else ""


def sentences(text):
    return [s.strip() for s in _SPLIT.split(str(text or "")) if s.strip()]


def has_citation(sentence):
    """فيه مصدر حديث بصيغة إسناد؟ الكلمة لوحدها مش مصدر.

    بيتطابق مع النسخة المطبَّعة كمان: الإسناد المكتوب مشكولاً («رَوَاهُ
    البُخَارِيُّ») كان مش بيتعرف عليه، فالنص الموثّق كان بيترفض كأنه بلا مصدر.
    """
    return _matches(_SOURCE_RX, sentence)


def is_hadith_quote(sentence):
    return any(rx.search(sentence) for rx in _QUOTE_RX)


def is_verse_quote(sentence):
    return any(rx.search(sentence) for rx in _VERSE_RX)


def has_verse_ref(sentence):
    return bool(_SURA_RX.search(sentence) and _DIGIT_RX.search(sentence))


def _issue_kind(sentence):
    """(نوع المخالفة، السبب) في الجملة، أو (None، "") لو مفيش مخالفة.

    الحارس بيقفل على الشك: الحديث لازم يكون في قايمة النصوص المقبولة، والآية
    لازم مرجعها يتحقق ولفظها يطابق نص عندنا. الصيغة لوحدها («رواه البخاري»،
    «سورة البقرة 999») مش دليل، وكانت هي اللي بتعدّي الحديث المختلق والآية
    المفبركة.
    """
    if is_hadith_quote(sentence):
        if not has_citation(sentence):
            return "hadith", "quoted without any source"
        ok, why = hadith_ok(sentence)
        if not ok:
            return "hadith_unverified", why
    if is_verse_quote(sentence):
        ok, why = verse_ref_ok(sentence)
        if not ok:
            return "verse", why
        corpus = quran_corpus.load()
        if corpus is None:
            # مفيش نص موثوق: الحارس بيقفل، والمشهد بيتشال (قاعدة fix 3).
            return "verse_unverified", (
                "no Quran text bundled to check the wording against")
        why = verse_mismatch(sentence, corpus)
        if why:
            return "verse", why
    if _matches(_ATTRIBUTION_RX, sentence):
        # نسبة لصحابي من غير إسناد: كانت بتعدّي لأن الحارس مكانش بيعرفها.
        if not has_citation(sentence):
            return "attribution", "نسبة لصحابي بدون مصدر موثّق"
        ok, why = hadith_ok(sentence)
        if not ok:
            return "hadith_unverified", why
    if _matches(_RULING_RX, sentence):
        return "ruling", "gives a ruling in a disputed matter"
    return None, ""


def violations(data):
    """قايمة مشاكل: {"scene": رقم, "kind": "hadith"|"verse"|"ruling", "sentence": النص}."""
    out = []
    for i, scene in enumerate((data or {}).get("scenes") or []):
        for s in sentences(scene.get("narration", "")):
            kind, why = _issue_kind(s)
            if kind:
                out.append({"scene": i, "kind": kind, "why": why, "sentence": s})
    for field in ("title", "description"):
        for s in sentences((data or {}).get(field, "")):
            kind, why = _issue_kind(s)
            if kind:
                out.append({"scene": None, "kind": kind, "why": why,
                            "field": field, "sentence": s})
    return out


RISKY_KINDS = ("attribution", "ruling", "hadith_unverified")


def _sources(data):
    src = (data or {}).get("sources")
    if isinstance(src, str):
        src = [src]
    return [str(x).strip() for x in (src or []) if str(x).strip()]


def sources_problem(data):
    """سبب الرفض لو فيه نسبة/حكم ومفيش مصادر، أو "" لو سليم.

    قاعدة ٣٠ ديسمبر (طلب المستخدم): سكربت فيه نسبة لصحابي أو حكم شرعي و
    `sources` فاضي → البوابة **ترفض**، مش تحذّر. المصدر هو اللي بيفرق بين
    نقل موثّق ونقل مرسل.
    """
    if _sources(data):
        return ""
    risky = [i for i in violations(data) if i["kind"] in RISKY_KINDS]
    if not risky:
        return ""
    kinds = sorted({i["kind"] for i in risky})
    return "نسبة أو حكم شرعي بلا مصادر (sources فاضي): %s" % ", ".join(kinds)


def issues_in_texts(texts):
    """مخالفات في نصوص جاهزة (زي نسخة التشكيل اللي بتتقرا بصوت)."""
    out = []
    for i, t in enumerate(texts or []):
        for s in sentences(t):
            kind, why = _issue_kind(s)
            if kind:
                out.append({"scene": i, "kind": kind, "why": why, "sentence": s})
    return out


def correction_prompt(data, issues):
    lines = "\n".join("- [%s] %s" % (i["kind"], i["sentence"]) for i in issues[:20])
    scenes = [{"narration": x.get("narration", "")} for x in data.get("scenes") or []]
    return (RULES + "\n\n"
            "النص التالي فيه مخالفات للقواعد دي:\n" + lines + "\n\n"
            "أعد كتابة المشاهد بحيث تتصلح المخالفات: اشيل أي حديث غير مثبت، "
            "واذكر مصدر أي حديث أو آية باقية، واشيل أي فتوى أو ترجيح في مسألة خلافية، "
            "من غير ما تخترع معلومات جديدة ومن غير ما تغيّر عدد المشاهد أو المعنى العام.\n"
            'أعد JSON فقط: {"scenes": [{"narration": "..."}]}\n\n'
            + __import__("json").dumps({"scenes": scenes}, ensure_ascii=False))


def _shape_problem(res, want):
    """إيه الغلط بالظبط في شكل رد التصحيح؟ None معناه الشكل سليم.

    السطر القديم كان بيقول «الشكل غلط» وخلاص، فما كانش يبان الفرق بين
    موديل بيرجع مفتاح ناقص وموديل بيرجع عدد مشاهد غلط أو رد فاضي.
    """
    if not isinstance(res, dict):
        return "top level is %s, not an object" % type(res).__name__
    if "scenes" not in res:
        keys = ", ".join(sorted(str(k) for k in res)[:6]) or "none"
        return "no scenes key (got: %s)" % keys
    scenes = res.get("scenes")
    if not isinstance(scenes, list):
        return "scenes is %s, not a list" % type(scenes).__name__
    if not scenes:
        return "scenes is empty"
    if len(scenes) != want:
        return "got %d scene(s), expected %d" % (len(scenes), want)
    bad = [i for i, x in enumerate(scenes)
           if not isinstance(x, dict) or not str(x.get("narration") or "").strip()]
    if bad:
        return "scene %s has no narration text" % ", ".join(str(i + 1) for i in bad[:4])
    return None


def _report(issues):
    return " | ".join("%s (%s): %s" % (i["kind"], i.get("why") or "-", i["sentence"][:90])
                      for i in issues[:3])


def check_and_fix(data, gemini_fn, cfg=None, log=print):
    """يصلّح المخالفات مرة واحدة بجيميني، وبيرمي لو فضلت مخالفة.

    التصليح الصامت (حذف الجملة) اتشال: الفيديو ما ينفعش يتنشر بنص الحارس
    رفضه، ولا ينفع يتنشر بنص اتعدّل من غير ما حد يشوفه. لو التصليح فشل،
    البناء بيقف برسالة فيها المخالفات.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return data
    why = sources_problem(data)
    if why:
        raise PermanentError("حارس الدقة الشرعية رفض السكربت: " + why)
    issues = violations(data)
    if not issues:
        return data
    log("Religious guard: %d issue(s)" % len(issues))
    fixed = None
    if errors.quota_exhausted():
        # الكوتة خلصت خلاص في التشغيل ده: النداء محكوم عليه بالفشل، فبنروح
        # على طول لطريق الإسقاط (اللي هو أصلاً اللي بيحصل لما النداء يفشل).
        log("Religious guard: correction call skipped (Gemini quota exhausted in this "
            "run) - dropping the offending scene(s) instead")
    else:
        try:
            res = gemini_fn(correction_prompt(data, issues))
            why = _shape_problem(res, len(data.get("scenes") or []))
            if why is None:
                fixed = [str(x["narration"]) for x in res["scenes"]]
            else:
                log("Religious guard: correction response has the wrong shape: %s" % why)
        except (PermanentError,):
            raise
        except Exception as e:
            log("Religious guard: correction call failed: %r" % (e,))
    if fixed is not None:
        trial = {"scenes": [{"narration": t} for t in fixed]}
        left = violations(trial)
        if not left:
            for old, text in zip(data["scenes"], fixed):
                old["narration"] = text
            log("Religious guard: corrected by the model")
            return data
        log("Religious guard: %d issue(s) remain after correction" % len(left))
        issues = left
    return _drop_or_fail(data, issues, cfg, log)


def _strip(text, sentence):
    """يشيل جملة واحدة من نص (للعنوان والوصف، اللي مش ممكن يتشالوا زي المشهد)."""
    keep = [s for s in sentences(text) if s.strip() != sentence.strip()]
    return " ".join(keep).strip()


def _drop_or_fail(data, issues, cfg, log=print):
    """يسقط المشاهد المخالفة ويكمل، ويقف بس لو الإسقاط زاد عن الحد.

    القصة الواحدة اللي فيها حديث بلا مصدر مش سبب لضرب الفيديو كله، لكن لو
    الإسقاط زاد عن نسبة من المشاهد (أو المشهد مطلوب) البناء بيقف.
    """
    scenes = data.get("scenes") or []
    n = len(scenes)
    if not n:
        raise PermanentError("حارس الدقة الشرعية رفض السكربت: مفيش مشاهد")
    # العنوان والوصف: نشيل الجملة المخالفة، مش المشهد
    for v in issues:
        if v.get("scene") is None:
            field = v.get("field")
            if field and isinstance(data.get(field), str):
                data[field] = _strip(data[field], v["sentence"])
    bad = sorted({v["scene"] for v in issues if v.get("scene") is not None})
    if not bad:
        return data
    required = [i for i in bad if (scenes[i] or {}).get("required")]
    if required:
        raise PermanentError("حارس الدقة الشرعية رفض مشهد مطلوب: %s"
                             % _report([v for v in issues if v.get("scene") in required]))
    try:
        limit = float(cfg.get("religious_guard_max_dropped_scenes", 0.2))
    except (TypeError, ValueError):
        limit = 0.2
    if len(bad) >= n:
        raise PermanentError("حارس الدقة الشرعية رفض كل المشاهد: %s" % _report(issues))
    if len(bad) > limit * n:
        raise PermanentError("حارس الدقة الشرعية: %d مشهد مخالف من %d، أكتر من الحد %.0f%%: %s"
                             % (len(bad), n, limit * 100, _report(issues)))
    by_scene = {}
    for v in issues:
        if v.get("scene") is not None:
            by_scene.setdefault(v["scene"], v)
    for i in bad:
        log("Religious guard: dropped scene %d (%s): %s"
            % (i + 1, by_scene[i]["kind"], by_scene[i]["sentence"][:80]))
    drop = set(bad)
    data["scenes"] = [sc for i, sc in enumerate(scenes) if i not in drop]
    data["religious_dropped"] = [i + 1 for i in bad]
    log("Religious guard: %d scene(s) dropped, continuing with %d"
        % (len(bad), len(data["scenes"])))
    return data


def guard_edit(before, after, cfg=None, where="", log=print):
    """مرحلة عدّلت النص: المشهد المخالف يرجع لنصه القديم اللي عدّى الحارس.

    نفس سياسة الإسقاط في check_and_fix: المحتوى المخالف مايتنشرش والبناء
    بيكمل، والوقف بس لو الإصلاح زاد عن الحد أو المشهد مطلوب أو كل المشاهد
    اتغيّرت. بيرجع `after` معدّلة.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return after
    old_scenes = (before or {}).get("scenes") or []
    scenes = (after or {}).get("scenes") or []
    if not scenes:
        return after
    bad = []
    for i, sc in enumerate(scenes):
        for field in ("narration", "tts"):
            for sentence in sentences(sc.get(field) or ""):
                kind, _why = _issue_kind(sentence)
                if kind:
                    bad.append((i, field, kind, sentence))
                    break
            else:
                continue
            break
    if not bad:
        return after
    try:
        limit = float(cfg.get("religious_guard_max_dropped_scenes", 0.2))
    except (TypeError, ValueError):
        limit = 0.2
    n = len(scenes)
    required = [i for i, _f, _k, _s in bad if (scenes[i] or {}).get("required")]
    if required:
        raise PermanentError("حارس الدقة الشرعية رفض مشهد مطلوب بعد %s: %s"
                             % (where or "التعديل", _report(
                                 [{"kind": k, "sentence": t} for _i, _f, k, t in bad])))
    if len({i for i, _f, _k, _s in bad}) >= n or len(bad) > limit * n:
        raise PermanentError(
            "حارس الدقة الشرعية: %s أدخل مخالفات في %d مشهد من %d، أكتر من الحد %.0f%%: %s"
            % (where or "التعديل", len({i for i, _f, _k, _s in bad}), n, limit * 100,
               _report([{"kind": k, "sentence": t} for _i, _f, k, t in bad])))
    for i, field, kind, sentence in bad:
        old = old_scenes[i] if i < len(old_scenes) else {}
        for f in ("narration", "tts"):
            scenes[i][f] = str(old.get(f) or "")
        log("%s reverted scene %d (%s): %s"
            % (where or "Guard", i + 1, kind, sentence[:80]))
    return after


def verify_or_raise(data, cfg=None, where="", log=print):
    """يرمي لو فيه مخالفة بعد أي تعديل على النص (تدقيق، تشكيل، توسيع).

    النص بيتغير بعد الحارس في تلات مراحل، وكل واحدة لازم تعيد الفحص: النسخة
    المشكّلة (tts) هي اللي بتتقرا بصوت، فتغييرها معناه تغيير اللي بيتنشر.
    """
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return data
    why = sources_problem(data)
    if why:
        raise PermanentError("حارس الدقة الشرعية رفض النص بعد %s: %s"
                             % (where or "التعديل", why))
    issues = []
    for i, sc in enumerate((data or {}).get("scenes") or []):
        for field in ("narration", "tts"):
            for s in sentences(sc.get(field) or ""):
                kind, _why = _issue_kind(s)
                if kind:
                    issues.append({"scene": i, "field": field, "kind": kind,
                                   "sentence": s})
    if issues:
        raise PermanentError("حارس الدقة الشرعية رفض النص بعد %s (%d مخالفة): %s"
                             % (where or "التعديل", len(issues), _report(issues)))
    return data
