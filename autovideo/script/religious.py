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
"""
import re

from autovideo import config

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

# بصمة نصية تدل على نقل حديث أو قول منسوب.
QUOTE_PATTERNS = (
    r"قال\s+(?:رسول\s+الله|النبي|النبي\s+ﷺ|ﷺ)[^.]{0,60}[:«\"]",
    r"عن\s+النبي[^.]{0,40}[:«\"]",
    r"روى\s+[^.]{0,40}[:«\"]",
    r"في\s+الحديث[^.]{0,40}[:«\"]",
    r"ورد\s+في\s+الحديث[^.]{0,40}[:«\"]",
)
SOURCE_MARKERS = (
    "البخاري", "مسلم", "الترمذي", "أبو داود", "أبوداود", "النسائي", "ابن ماجه",
    "أحمد", "الموطأ", "متفق عليه", "صحيح", "سورة", "آية", "القرآن", "رواه",
)
RULING_PATTERNS = (
    r"\bيجوز\b", r"\bلا\s+يجوز\b", r"\bيحرم\b", r"\bحرام\b", r"\bحلال\b",
    r"\bفتوى\b", r"\bالحكم\s+الشرعي\b", r"\bالمذهب\s+ال(?:حنفي|مالكي|شافعي|حنبلي)\b",
)
_SPLIT = re.compile(r"(?<=[.!؟?])\s+")
_QUOTE_RX = [re.compile(p) for p in QUOTE_PATTERNS]
_RULING_RX = [re.compile(p) for p in RULING_PATTERNS]


def enabled(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    return bool(cfg.get("religious_guard", True))


def prompt_block(cfg=None):
    """النص اللي بيتضاف لبرومبت كتابة السيناريو، أو فاضي لو الحارس مقفول."""
    return RULES if enabled(cfg) else ""


def sentences(text):
    return [s.strip() for s in _SPLIT.split(str(text or "")) if s.strip()]


def _has_source(sentence):
    return any(m in sentence for m in SOURCE_MARKERS)


def _hadith_issue(sentence):
    if not any(rx.search(sentence) for rx in _QUOTE_RX):
        return False
    return not _has_source(sentence)


def _ruling_issue(sentence):
    return any(rx.search(sentence) for rx in _RULING_RX)


def violations(data):
    """قايمة مشاكل: {"scene": رقم, "kind": "hadith"|"ruling", "sentence": النص}."""
    out = []
    for i, scene in enumerate((data or {}).get("scenes") or []):
        for s in sentences(scene.get("narration", "")):
            if _hadith_issue(s):
                out.append({"scene": i, "kind": "hadith", "sentence": s})
            elif _ruling_issue(s):
                out.append({"scene": i, "kind": "ruling", "sentence": s})
    for field in ("title", "description"):
        for s in sentences((data or {}).get(field, "")):
            if _hadith_issue(s):
                out.append({"scene": None, "kind": "hadith", "field": field, "sentence": s})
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


def _strip(text, sentence):
    keep = [s for s in sentences(text) if s.strip() != sentence.strip()]
    return " ".join(keep).strip()


def check_and_fix(data, gemini_fn, cfg=None, log=print):
    """يصلّح المخالفات مرة واحدة بجيميني، ولو فضلت بيشيل الجملة المخالفة."""
    cfg = config.CFG if cfg is None else cfg
    if not enabled(cfg):
        return data
    issues = violations(data)
    if not issues:
        return data
    log("Religious guard: %d issue(s)" % len(issues))
    try:
        res = gemini_fn(correction_prompt(data, issues))
        sc = (res or {}).get("scenes") or []
        if len(sc) == len(data.get("scenes") or []) and all(x.get("narration") for x in sc):
            for old, new in zip(data["scenes"], sc):
                old["narration"] = new["narration"]
    except Exception as e:
        log("Religious guard fix skipped: %r" % (e,))
    still = violations(data)
    if still:
        for v in still:
            if v.get("scene") is None:
                field = v.get("field")
                if field and isinstance(data.get(field), str):
                    data[field] = _strip(data[field], v["sentence"])
                continue
            scene = data["scenes"][v["scene"]]
            scene["narration"] = _strip(scene.get("narration", ""), v["sentence"])
        log("Religious guard: %d sentence(s) removed" % len(still))
    return data
