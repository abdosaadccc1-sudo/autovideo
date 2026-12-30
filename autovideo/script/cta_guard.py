"""حارس كلمات الـCTA: تصحيح تلقائي لكلمات ثابتة، وتحذير لكلمات مشكوك فيها.

ليه: نموذج الكتابة طلّع في فيديو ٢٩ ديسمبر كلمة «الإشترال» بدل «الاشتراك»
في سطر الاشتراك. الكلمة دي بتتقال في آخر كل فيديو، والغلط فيها بيسمعه
المشاهد في كل مرة. سطر الـCTA ثابت في الكود، فالكلمة الصح تتكتب في مكان
واحد، وأي نسخة غلط ترجع من النموذج تتصلح قبل الرندر.

قاعدتان:
- `WRONG_WORDS`: أخطاء شكلها واحد دايمًا (زي «الإشترال»)، فبتتصحح تلقائيًا.
- `SUSPECT_WORDS`: كلمات مشكوك فيها بس الكلمة الصح بتعتمد على السياق
  (زي «الخفاء» اللي ممكن تكون «الخفين» أو «الخف») — دي بتتسجل تحذير
  للمراجعة، ومابتتغيرش لوحدها.
"""
import re

# سطر الـCTA الرسمي: المصدر الوحيد اللي بيتكتب في البرومبت وبيتراجع عليه.
CTA_LINE = ("لو أَعْجَبَك المحتوى، لا تَنْسَ الاشتراك وتفعيل زر الجرس.")
# «عجبك» مش «أعجبك»، و«تنسى» مش «تنسَ»: الفعل هنا منصوب بحذف الياء.
# السطر ده بيتقال في آخر كل فيديو، فالتصحيح هنا بيوصل لكل فيديو جديد.

# تصحيح تلقائي: الغلط -> الصح. الشكل المشكّل والمسطّر في المفتاح، والمطابقة
# بتسمح بالحركات بين الحروف، فالنسخة المشكّلة والمسطّرة الاتنين بيتصححوا.
WRONG_WORDS = {
    "الإشترال": ("الْاِشْتِرَاك", "الاشتراك"),
    "الاشترال": ("الْاِشْتِرَاك", "الاشتراك"),
    "الإشتراك": ("الْاِشْتِرَاك", "الاشتراك"),   # رسم الهمزة: الصوت واحد، والصح همزة وصل
    # و«خُلْع» بتتقال هنا بفتح الخاء والعين، فالتصحيح بيكتب الحركة حتى لو
    # الكلمة جت مسطّرة — الحركة الغلط هي أصل المشكلة.
    "خلع": ("خَلْعَ", "خَلْعَ"),
}

# كلمات بتتسجل تحذير بس. مش بنغيّرها لأن الصح فيها بيتحدد من الجملة.
SUSPECT_WORDS = ("الخفاء",)

# اقتراح لكل كلمة مشكوك فيها، بيتطبع في التحذير عشان المراجع يعرف البديل
# من غير ما يدوّر. «الخفاء» كلمة عربية سليمة (الستر/الاختفاء)، فمش بنغيّرها
# لوحدنا: في سياق مسح الخفين المراد «الخُفَّيْن»، وفي سياق تاني الكلمة صح.
SUSPECT_HINTS = {"الخفاء": "الْخُفَّيْن"}


def hint_for(word):
    """الاقتراح المكتوب للكلمة المشكوك فيها، أو "" لو مفيش."""
    return SUSPECT_HINTS.get(str(word or "").strip(), "")

_AR = "\u0621-\u064A"
_DIAC = "\u064B-\u0652\u0670\u0640\u06D6-\u06ED"
_EQUIV = {"ا": "اأإآٱ", "ي": "يى", "ه": "هة"}


def _pattern(word):
    """نمط كلمة كاملة، بيسمح بحركات بين الحروف وباختلافات الرسم."""
    parts = []
    for ch in re.sub("[%s]" % _DIAC, "", word):
        if ch in _EQUIV:
            parts.append("[%s][%s]*" % (_EQUIV[ch], _DIAC))
        else:
            parts.append("%s[%s]*" % (re.escape(ch), _DIAC))
    body = "".join(parts)
    return re.compile("(?<![%s%s])%s(?![%s%s])" % (_AR, _DIAC, body, _AR, _DIAC))


_PATTERNS = [(w, _pattern(w), fix) for w, fix in WRONG_WORDS.items()]


def fix_text(text):
    """(النص المصحّح، عدد التصحيحات). النص اللي مالوش غلط بيرجع زي ما هو."""
    t = str(text or "")
    if not t:
        return t, 0
    n = 0
    for _word, rx, (fixed_diac, fixed_plain) in _PATTERNS:
        def _sub(m, fd=fixed_diac, fp=fixed_plain):
            nonlocal n
            n += 1
            # لو الكلمة اللي اتلقت مشكّلة، نكتب التصحيح مشكّل، وإلا مسطّر
            return fd if re.search("[%s]" % _DIAC, m.group(0)) else fp
        t = rx.sub(_sub, t)
    return t, n


def fix_script(data):
    """يصحح كل النصوص اللي بتتقال أو بتتعرض في السكربت. بيرجع عدد التصحيحات.

    بيرجع dict كما هو (نفس المرجع) عشان يفضل استخدامه في الـpipeline زي ما هو.
    """
    total = 0
    for scene in (data or {}).get("scenes") or []:
        if not isinstance(scene, dict):
            continue
        for key in ("narration", "tts", "chapter"):
            if isinstance(scene.get(key), str):
                scene[key], n = fix_text(scene[key])
                total += n
    for key in ("title", "description"):
        if isinstance((data or {}).get(key), str):
            data[key], n = fix_text(data[key])
            total += n
    if total:
        print("CTA GUARD: %d تصحيح تلقائي في نص السكربت" % total, flush=True)
    return total


def scan(data):
    """كلمات مشكوك فيها لسه في السكربت: [(الكلمة، المشهد)] للمراجعة بس."""
    hits = []
    for i, scene in enumerate((data or {}).get("scenes") or [], 1):
        if not isinstance(scene, dict):
            continue
        text = " ".join(str(scene.get(k) or "") for k in ("narration", "tts"))
        flat = re.sub("[%s]" % _DIAC, "", text)
        for w in SUSPECT_WORDS:
            if _pattern(w).search(flat) or re.search(
                    r"(?<![%s])%s(?![%s])" % (_AR, re.escape(w), _AR), flat):
                hits.append((w, i))
    return hits
