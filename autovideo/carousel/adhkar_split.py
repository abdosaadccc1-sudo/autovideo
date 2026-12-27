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

اللي البيانات ما بتسمحش بيه: نص كامل بصيغة المساء. الملاحظة في القوس
جزء من الذكر مش الذكر كله، فتأليف النص الكامل مش شغل كود.
"""
import re

# ملاحظة المساء بين قوسين مربعين: [وإذا أمسى قال: ...]
_EVENING_NOTE = re.compile(r"\[\s*وإذا أمسى[^\]]*\]")
_MORNING_ONLY = "إذا أصبح"
_EVENING_ONLY = "إذا أمسى"


def strip_notes(text):
    """النص من غير ملاحظات «وإذا أمسى قال: ...» ومن غير مسافات مكررة."""
    return re.sub(r"\s+", " ", _EVENING_NOTE.sub(" ", str(text or ""))).strip()


def has_evening_variant(text):
    return bool(_EVENING_NOTE.search(str(text or "")))


def for_slot(items, hour):
    """الأذكار المناسبة للساعة، مرتبة من نقطة بداية مختلفة لكل سلوت."""
    morning = int(hour) < 12
    out = []
    for it in items or []:
        text = str(it.get("text") or "")
        evening_only = (_EVENING_ONLY in text and _MORNING_ONLY not in text
                        and not has_evening_variant(text))
        morning_only = _MORNING_ONLY in text and _EVENING_ONLY not in text
        if morning and evening_only:
            continue
        if not morning and (morning_only or has_evening_variant(text)):
            continue
        item = dict(it)
        item["text"] = strip_notes(text)
        out.append(item)
    if not out:
        return []
    # المساء يبدأ من نص القايمة، فالشريحة الأولى مختلفة عن شريحة الصبح.
    start = 0 if morning else len(out) // 2
    return out[start:] + out[:start]
