"""فصل أذكار الصبح عن أذكار المساء من التصنيف المشترك.

التصنيف 0 في `adhkar_raw_1.json` اسمه «أذكار الصباح والمساء»: النص الأساسي
بصيغة الصبح، و٦ أذكار منهم جواها قوس مربّع فيه ملاحظة المساء:

    ((أَصْبَحْنَا وَأَصْبَحَ الْمُلْكُ لِلَّهِ ...)). [وإذا أمسى قال: أمسينا ...]

فاللي البيانات بتسمح بيه:
- ملاحظات «وإذا أمسى قال: ...» تتشال من الشرائح (هي ملاحظة في الكتاب،
  مش جزء من الذكر، وكانت بتطلع في الشريحة زي ما هي).
- الذكر اللي بصيغة الصبح بس مايتعرضش في سلوت المساء، والعكس.
- الذكر اللي مالوش صيغة زمنية (آية الكرسي، المعوذات، سيد الاستغفار...)
  بيتعرض في الاتنين - وهو فعلاً نفس الذكر في الصبح والمساء.
- كل سلوت بيبدأ من مكان مختلف في القايمة، فالشرائح الستة اللي بتظهر
  في ٠٥:٣٠ مش هي هي اللي في ١٧:٠٠.

نص المساء الكامل: بيتاخد **من القوس نفسه** لما القوس فيه الذكر كامل
(`evening_text`). الأقواس اللي فيها «...» مقصوصة في المصدر، والذكر 3 قوسه
جزئين (بداية + وسط) فمحتاج تركيب - دول ما بيتعرضوش في المساء وبيتبلّغ
عنهم بـ`unresolved_evening`، لأن تأليف نص ديني ممنوع.
"""
import re

# ملاحظة المساء بين قوسين مربعين: [وإذا أمسى قال: ...]
_EVENING_NOTE = re.compile(r"\[\s*وإذا أمسى[^\]]*\]")
_MORNING_ONLY = "إذا أصبح"
_EVENING_ONLY = "إذا أمسى"


def strip_notes(text):
    """النص من غير ملاحظات «وإذا أمسى قال: ...» ومن غير مسافات مكررة."""
    return re.sub(r"\s+", " ", _EVENING_NOTE.sub(" ", str(text or ""))).strip()


# نص المساء بعد «قال:» جوه القوس.
_EVENING_SAID = re.compile(r"قال\s*:\s*([^\]]+)\]")

# الأذكار اللي قوس المساء بتاعها فيه الذكر **كامل** (مش بداية ولا وسط،
# ومش مقصوص بـ«...»). اللي مش هنا بيتسقط في المساء زي الأول:
#   3  - قوسه جزئين: «أمسينا وأمسى الملك لله» + «رب أسألك خير ما في هذه الليلة…»
#   6  - «اللهم إني أمسيت...»
#   7  - «اللهم ما أمسى بي...»
#   16 - «أمسينا على فطرة الإسلام...»
_COMPLETE_EVENING = frozenset({4, 15})

# نصوص المساء اللي مش كاملة في القوس، مكتوبة هنا من حصن المسلم على
# sunnah.com بالحرف. الـ16: الموقع بيطبع الصيغتين في نفس السطر
# «أَصْبَحْنا[أَمْسَينا] على فطرة الإسلام...» فالصيغة المسائية هي نفس
# الذكر بالكلمة اللي المصدر حددها، والباقي ما اتغيّرش.
EVENING_SOURCE = {
    16: ("أمسينا على فطرة الإسلام، وعلى كلمة الإخلاص، وعلى دين نبينا محمد "
         "وعلى ملة أبينا إبراهيم حنيفاً مسلماً وما كان من المشركين"),
}

# مصدر كل نص مساء على sunnah.com (حصن المسلم) - للتوثيق ولينك الـPR.
EVENING_SOURCE_URL = {
    4: "https://sunnah.com/hisn:78",
    15: "https://sunnah.com/hisn:89",
    16: "https://sunnah.com/hisn:90",
}


def has_evening_variant(text):
    return bool(_EVENING_NOTE.search(str(text or "")))


def _item_id(item):
    try:
        return int(item.get("id"))
    except (TypeError, ValueError, AttributeError):
        return None


def evening_text(item):
    """نص المساء الكامل، أو None لو المصدر مش معطي نص كامل.

    مفيش أي تأليف: إما من `EVENING_SOURCE` (حصن المسلم على sunnah.com)،
    أو من القوس اللي في `adhkar_raw_1.json` نفسه. القوس اللي فيه «...»
    بيترفض.
    """
    did = _item_id(item)
    if did in EVENING_SOURCE:
        return EVENING_SOURCE[did]
    if did not in _COMPLETE_EVENING:
        return None
    note = _EVENING_NOTE.search(str(item.get("text") or ""))
    if not note:
        return None
    said = _EVENING_SAID.search(note.group(0))
    if not said:
        return None
    body = re.sub(r"\s+", " ", said.group(1)).strip()
    if not body or "..." in body or "…" in body:
        return None
    return body


def unresolved_evening(items):
    """ids الأذكار اللي ليها صيغة مساء في المصدر ومفيش لها نص كامل.

    دي اللي بتسقط من كاروسيل المساء، ومحتاجة قرار: إما مصدر تاني للنص
    الكامل، أو تفضل صبح فقط.
    """
    out = []
    for it in items or []:
        if has_evening_variant(it.get("text")) and evening_text(it) is None:
            out.append(_item_id(it))
    return out


def source_url(item):
    """لينك النص في حصن المسلم، أو None لو النص جاي من القوس نفسه."""
    return EVENING_SOURCE_URL.get(_item_id(item))


def for_slot(items, hour):
    """الأذكار المناسبة للساعة، مرتبة من نقطة بداية مختلفة لكل سلوت."""
    morning = int(hour) < 12
    out = []
    for it in items or []:
        text = str(it.get("text") or "")
        note = has_evening_variant(text)
        evening_only = (_EVENING_ONLY in text and _MORNING_ONLY not in text
                        and not note)
        morning_only = _MORNING_ONLY in text and _EVENING_ONLY not in text
        if not morning and note:
            # القوس فيه صيغة المساء: نعرض الذكر بصيغة المساء لو النص كامل،
            # وإلا ما نعرضهوش خالص بدل ما نعرض صيغة الصبح في سلوت المساء.
            evening = evening_text(it)
            if evening:
                item = dict(it)
                item["text"] = evening
                out.append(item)
            continue
        if morning and evening_only:
            continue
        if not morning and morning_only:
            continue
        item = dict(it)
        item["text"] = strip_notes(text)
        out.append(item)
    if not out:
        return []
    # المساء يبدأ من نص القايمة، فالشريحة الأولى مختلفة عن شريحة الصبح.
    start = 0 if morning else len(out) // 2
    return out[start:] + out[:start]
