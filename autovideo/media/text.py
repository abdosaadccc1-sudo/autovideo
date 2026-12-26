"""النص العربي: تنظيف، تطبيع، ونسبة تشابه، وتشكيل التعليق قبل النطق.

التشكيل نداء Gemini، فبيدخل كدالة من برّه (gemini_fn) عشان الملف ده يفضل
من غير أي اعتماد على الشبكة.
"""
import json
import re
import time

from autovideo import config

_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")


def strip_tashkeel(t):
    return _TASHKEEL.sub("", t)


def basic_clean(t):
    """يشيل الرموز اللي بتتلغبط في النطق، ويحوّل الشرطات لفواصل."""
    t = re.sub(r"[*#_`~<>\[\]{}|\\]", " ", t)
    t = (t.replace("%", " بالمئة").replace("&", " و ")
         .replace("\u200f", "").replace("\u200e", ""))
    t = re.sub(r"\s*[-–—]\s*", "، ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def norm_words(t):
    t = strip_tashkeel(t)
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return re.findall(r"[\u0621-\u064A]+", t)


def word_recall(orig, new):
    """نسبة كلمات الأصل اللي موجودة في النص الجديد (للتحقق من التشكيل)."""
    o = norm_words(orig)
    if not o:
        return 1.0
    n = set(norm_words(new))
    return sum(1 for w in o if w in n) / len(o)


def tts_text(scene):
    """النص اللي بيتنطق: النسخة المشكّلة لو موجودة، وإلا التعليق منظّف."""
    return scene.get("tts") or basic_clean(scene["narration"])


def _tashkeel_prompt(narrations, mode):
    if mode == "full":
        rule1 = "شكّل كل كلمة تشكيلا كاملا صحيحا بالإعراب الكامل."
    elif mode == "light":
        rule1 = ("شكّل كل كلمة تشكيلا كاملا مع الشدّة، من غير حركات الإعراب "
                 "على أواخر الكلمات (القراءة بالوقف كما يفعل المذيعون).")
    elif mode == "minimal":
        rule1 = ("لا تشكّل النص كله. ضع التشكيل فقط على الكلمات التي قد تُقرأ خطأ "
                 "أو يلتبس معناها (كلمتان من كل عشر كلمات تقريبا على الأكثر)، "
                 "مثل الأسماء النادرة والكلمات المتشابهة في الرسم. "
                 "اترك باقي الكلمات بدون تشكيل تماما.")
    else:
        rule1 = "لا تضع أي تشكيل على الإطلاق. اترك الكلمات العربية بدون حركات."
    if mode in ("none", "minimal"):
        rule5 = ("حافظ على الجمل بطولها الطبيعي ولا تقطّعها. أضف فاصلة أو نقطة "
                 "فقط حيث تلزم وقفة طبيعية، وقسّم فقط الجمل التي تزيد عن ٢٥ كلمة. ")
    else:
        rule5 = ("قسّم الجمل الطويلة إلى جمل قصيرة بفواصل ونقاط في أماكن "
                 "التنفس الطبيعي (الجملة بين ٨ و١٦ كلمة تقريبا). ")
    shk = "" if mode == "none" else " مشكولة"
    return (
        "أنت خبير نطق للنصوص العربية الموجهة لمحركات تحويل النص إلى كلام (TTS). "
        "سأعطيك تعليقا صوتيا مقسما إلى مشاهد. لكل مشهد أعد نسخة مهيأة للنطق وفق القواعد:\n"
        "1) " + rule1 + "\n"
        "2) لا تغيّر الكلمات ولا تضف ولا تحذف أي معلومة. "
        "التغيير الوحيد المسموح: ما في البنود 3 و4 والترقيم.\n"
        "3) اكتب الأرقام والسنوات والنسب والوحدات حروفا عربية" + shk +
        " كما تُنطق (مثال: ١٩٦٩ ← ألف وتسعمائة وتسعة وستون، "
        "٥٠٪ ← خمسون بالمئة، km ← كيلومتر).\n"
        "4) الأسماء الأجنبية والاختصارات اكتبها بحروف عربية" + shk +
        " بنطق قريب جدا من النطق الأصلي (NASA ← ناسا).\n"
        "5) " + rule5 +
        "احتفظ بعلامة الاستفهام في الأسئلة. لا تستخدم أقواسا ولا شرطات "
        "ولا نجوما ولا رموزا ولا إيموجي.\n"
        'أعد JSON فقط بهذا الشكل: {"scenes": [{"tts": "..."}]} '
        'وبنفس عدد المشاهد وبنفس الترتيب.\n\n'
        + json.dumps(narrations, ensure_ascii=False))


def add_tashkeel(data, gemini_fn, mode=None, cfg=None, min_recall=0.8):
    """يضيف نسخة مشكّلة لكل مشهد، وبيرفض أي مشهد اتغيرت كلماته.

    بيرجع نفس data معدّلة. مفيش استثناء بيطلع من هنا: أي فشل بيسيب النص زي ما هو.
    """
    cfg = config.CFG if cfg is None else cfg
    if mode is None:
        if not cfg.get("tashkeel", True):
            return data
        # لوحة الإعدادات (custom_settings.json) بتغلب config.json، والأصل
        # "light": تشكيل كامل على كل حروف الكلمة من غير حركات الإعراب على
        # آخر الكلمة، زي قراءة المذيعين - أنسب للنطق الآلي من "full".
        custom_mode = (config.custom() or {}).get("tashkeel_mode")
        mode = custom_mode or cfg.get("tashkeel_mode", "light")
    prompt = _tashkeel_prompt([x["narration"] for x in data["scenes"]], mode)
    res = None
    for attempt in range(2):
        try:
            res = gemini_fn(prompt)
            break
        except Exception as e:
            print("Tashkeel attempt %d failed: %s" % (attempt + 1, repr(e)[:80]))
            time.sleep(10)
    try:
        sc = res.get("scenes", []) if isinstance(res, dict) else []
        if len(sc) != len(data["scenes"]):
            print("Tashkeel skipped: bad response shape")
            return data
        ok = 0
        for old, new in zip(data["scenes"], sc):
            t = (new.get("tts") or "").strip() if isinstance(new, dict) else ""
            ratio = word_recall(old["narration"], t) if t else 0
            if t and ratio >= min_recall:
                old["tts"] = t
                ok += 1
            else:
                print("Tashkeel rejected for a scene (similarity %.2f)" % ratio)
        print("Tashkeel: %d/%d scenes" % (ok, len(data["scenes"])))
    except Exception as e:
        print("Tashkeel skipped:", repr(e)[:80])
    return data
