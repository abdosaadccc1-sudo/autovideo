"""كتابة سكربت حلقة عبر مسار Gemini الموجود في المشروع، بنفس شكل script.md.

الحارس الشرعي (autovideo.script.religious) بيتحقن في البرومبت، وبعد الرد
بيتفحص كل سطر؛ أي مخالفة = الحلقة تتوقف، مش تتنشر.
"""
import ast
import json
import re

from autovideo import config
from autovideo.script import religious, writer
from autovideo.stories import scriptdoc

MAX_SECTIONS = 12

PROMPT = """أنت كاتب حلقات لقناة «حكايات النور» على يوتيوب: قصص إسلامية مشوقة بصيغة عمودية قصيرة.

اكتب حلقة كاملة عن: {topic}

الشكل المطلوب (مهم جدًا):
- 10 إلى 12 قسمًا. كل قسم عنوان قصير زي «1. المقدمة» و«7. الاختبار الأول».
- كل قسم من 3 إلى 6 سطور. كل سطر جملة واحدة كاملة، تُقرأ بصوت واحد.
- السرد بأسلوب القناة وليس لفظ الحديث، وأي لفظ من الحديث نفسه يوضع بين «».
- المصدر (اسم الكتاب ورقمه) في الميتاداتا، مش في السرد.
- آخر قسمين: «ماذا نتعلم؟» ثم «الخاتمة» بدعوة قصيرة للمشاركة.
- لا تصف أشخاصًا ولا وجوهًا ولا مَلَكًا في أي سطر، ولا تطلب رسمه.

قواعد المحتوى الإلزامية:
{rules}
- ممنوع أي حديث مش مسجّل في قايمة الأحاديث المقبولة. لو الحديث مش فيها، اروِ القصة من غير لفظ الحديث.
- أي آية تُكتب **حرفيًا من نص المصحف** زي ما هو، من غير أي تصريف ولا مرادف ولا تغيير في كلمة.
- لو مش لاقي نص آية مطابق، أو مش متأكد من حديث صحيح مسجّل: **اختار قصة تانية** بدل ما تكتب من الذاكرة.

أعد JSON فقط، بدون أي كلام قبله أو بعده، بالشكل ده:
{{"title": "عنوان الحلقة", "meta": ["المصدر: ...", "ملاحظة للرسم: ..."],
  "sections": [{{"heading": "1. المقدمة", "lines": ["جملة", "جملة"]}}]}}
"""


def _clean(text):
    """الموديلات بترجّع أحيانًا علامات تنصيص مطبعية أو فاصلة زايدة - بنصلحها قبل json."""
    text = (text.replace("\u201c", '"').replace("\u201d", '"')
                .replace("\u2018", "'").replace("\u2019", "'"))
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return text


def _json_from(raw, log=print):
    text = _clean(str(raw or "").strip())
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    # لو الموديل لفّ الـJSON جوّه string
    try:
        outer = json.loads(text)
        if isinstance(outer, str):
            text = _clean(outer.strip())
    except ValueError:
        pass
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j <= i:
        log("SCRIPT RAW: %r" % text[:300])
        raise scriptdoc.StoryBlocked("رد الموديل مش JSON")
    body = text[i:j + 1]
    for parse in (json.loads, ast.literal_eval):
        try:
            data = parse(body)
        except (ValueError, SyntaxError):
            continue
        if isinstance(data, dict):
            return data
    log("SCRIPT RAW: %r" % body[:400])
    raise scriptdoc.StoryBlocked("رد الموديل مش JSON سليم")


def prompt(topic, cfg=None):
    rules = religious.prompt_block(cfg) or "لا تخترع حديثًا، واذكر مصدر كل حديث أو آية."
    return PROMPT.format(topic=topic.strip() or "قصة صحيحة مشهورة من قصص القرآن أو السنة", rules=rules)


FIX_NOTE = """

المحاولة السابقة اترفضت من الحارس الشرعي للأسباب دي:
{bad}

اكتب الحلقة من جديد والتزم حرفيًا:
- الاقتباس القرآني: انسخ نص المصحف كلمة بكلمة، مفيش أي تصرف.
- أي حديث مش في القايمة المقبولة: اشيله خالص.
- لو مش قادر تلتزم، اختار قصة تانية من القرآن أو من قصة مشهورة موثوقة.
"""


def generate(topic, cfg=None, log=print):
    """بيرجع scriptdoc.Doc جاهز، أو بيرفع StoryBlocked.

    لو الحارس رفض المحاولة الأولى، بيعيد التوليد مرة واحدة وبيلفّت نظر الموديل
    للمخالفات نفسها، وبعدها بيسيب الحارس في episode يوقف الحلقة لو لسه مكسورة.
    """
    cfg = config.CFG if cfg is None else cfg
    raw = writer.gemini(prompt(topic, cfg), cfg=cfg, role="script")
    doc = scriptdoc.from_json(_json_from(raw, log=log))
    bad = issues(doc, cfg)
    if bad:
        log("GUARD: %d مخالفة في المحاولة الأولى - إعادة توليد" % len(bad))
        for b in bad[:6]:
            log("  - %s" % b)
        fix = prompt(topic, cfg) + FIX_NOTE.format(
            bad="\n".join("- %s" % b for b in bad[:6]))
        try:
            raw2 = writer.gemini(fix, cfg=cfg, role="script")
            doc2 = scriptdoc.from_json(_json_from(raw2, log=log))
        except Exception as e:            # المحاولة التانية مش بتكسر التشغيل
            log("GUARD: إعادة التوليد فشلت (%r) - الحلقة هتتوقف عند الحارس" % e)
        else:
            if not issues(doc2, cfg):
                log("GUARD: المحاولة التانية عدّت")
                doc = doc2
            else:
                log("GUARD: المحاولة التانية لسه فيها مخالفات - الحلقة هتتوقف")
    if len(doc.sections) > MAX_SECTIONS:
        raise scriptdoc.StoryBlocked("أقسام أكتر من الحد: %d" % len(doc.sections))
    log("SCRIPT: %d قسم، %d سطر، %d كلمة" % (
        len(doc.sections), doc.count_lines(), len(" ".join(doc.lines).split())))
    return doc


def issues(doc, cfg=None):
    """مخالفات الحارس على سطور الحلقة (فاضية = سليمة)."""
    cfg = config.CFG if cfg is None else cfg
    if not religious.enabled(cfg):
        return []
    return religious.issues_in_texts(doc.lines) or []
