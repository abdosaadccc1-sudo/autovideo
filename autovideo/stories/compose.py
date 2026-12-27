"""طبقة المشاهد: كل قسم في الحلقة -> مشهد من مكتبة تراكيب، مش كود جديد لكل قصة.

المكتبة بتغطي اللقطات اللي أي قصة إسلامية هتحتاجها: مشي، قوم مجتمعون، ليل،
باب وبيت، ماء، جبل، كهف وصخرة، نور، مال وماشية، سوق، وشيخان. الاختيار من
كلمات القسم، فسكربت جديد من جيميني بيرندر من غير ما نكتب تركيبة يدوية.
"""
import re

BEATS = (
    ("cave", ("كهف", "صخرة", "سد", "مغارة")),
    ("mountain", ("جبل", "طور", "واد")),
    ("night", ("ليل", "نجوم", "ظلام", "سرى")),
    ("water", ("بئر", "ماء", "نهر", "لبن", "شرب", "عطش", "سقى")),
    ("herd", ("إبل", "ابل", "بقر", "غنم", "مال", "ناقة", "بقرة", "شاة", "ماشية")),
    ("light", ("نور", "ملك", "ضوء", "أضاء", "ملاك", "دعا", "دعاء", "فرج", "درس", "خاتمة")),
    ("door", ("باب", "بيت", "دار", "قصر", "غرفة")),
    ("market", ("سوق", "تاجر", "باع", "اشترى")),
    ("gather", ("شيخ", "أبوان", "ابوان", "جلس", "قوم", "ثلاثة", "نفر", "حيلة", "وفاء")),
    ("crowd", ("ناس", "جمع", "قبيلة", "مدينة", "قرية")),
    ("walk", ("مشي", "سفر", "خرج", "سار", "طريق", "رحلة")),
)

TEXT = {
    "cave": "electric",  # مش مستخدم، للتوضيح بس
}

SPECS = {
    "cave": {"bg": "cave", "main": 560, "side": 430, "cast": [
        {"k": "rock", "x": 560, "y": 1500, "s": 1.15}, {"k": "light", "x": 560},
        {"k": "man", "x": 300, "o": {"robe": "#2f7f78", "talk": 1}},
        {"k": "man", "x": 430, "o": {"robe": "#8a4a6b"}},
        {"k": "man", "x": 700, "o": {"robe": "#3f5f9a", "stick": 1}}]},
    "mountain": {"bg": "dusk", "main": 700, "side": 300, "cast": [
        {"k": "rock", "x": 760, "y": 1430, "s": 1.6},
        {"k": "man", "x": 300, "o": {"robe": "#3f5f9a", "stick": 1, "talk": 1}}]},
    "night": {"bg": "night", "main": 720, "side": 280, "cast": [
        {"k": "light", "x": 280}, {"k": "man", "x": 720, "o": {"robe": "#2f7f78", "talk": 1}}]},
    "water": {"bg": "valley", "main": 540, "side": 280, "cast": [
        {"k": "palm", "x": 90, "y": 1470}, {"k": "palm", "x": 990, "y": 1450, "s": 0.85},
        {"k": "man", "x": 540, "o": {"robe": "#3f5f9a", "stick": 1, "talk": 1}}]},
    "herd": {"bg": "valley", "main": 300, "side": 780, "cast": [
        {"k": "herd", "kind": "camel", "y": 1500, "p": 1.0},
        {"k": "herd", "kind": "sheep", "y": 1790, "p": 0.9},
        {"k": "man", "x": 260, "o": {"robe": "#2f7f78"}}]},
    "light": {"bg": "dawn", "main": 720, "side": 280, "cast": [
        {"k": "light", "x": 280}, {"k": "man", "x": 720, "o": {"robe": "#3f5f9a", "talk": 1}}]},
    "door": {"bg": "village", "main": 540, "side": 540, "cast": [
        {"k": "house", "x": 20, "y": 1420, "w": 220, "h": 250},
        {"k": "house", "x": 800, "y": 1430, "w": 260, "h": 300},
        {"k": "man", "x": 540, "o": {"robe": "#8a4a6b", "talk": 1}}]},
    "market": {"bg": "village", "main": 540, "side": 300, "cast": [
        {"k": "house", "x": 20, "y": 1420, "w": 220, "h": 250},
        {"k": "man", "x": 380, "o": {"robe": "#2f7f78"}},
        {"k": "man", "x": 700, "o": {"robe": "#8a4a6b", "talk": 1}},
        {"k": "beast", "kind": "camel", "x": 950, "y": 1760, "s": 0.8}]},
    "gather": {"bg": "village", "main": 430, "side": 760, "cast": [
        {"k": "elder", "x": 860, "y": 1560, "o": {"robe": "#8a6a4a"}},
        {"k": "elder", "x": 1000, "y": 1600, "o": {"robe": "#6b5a8a"}},
        {"k": "bowl", "x": 330, "y": 1450},
        {"k": "man", "x": 430, "o": {"robe": "#2f7f78", "talk": 1}}]},
    "crowd": {"bg": "village", "main": 540, "side": 300, "cast": [
        {"k": "man", "x": 240, "o": {"robe": "#8a4a6b", "talk": 1}},
        {"k": "man", "x": 540, "o": {"robe": "#3f5f9a"}},
        {"k": "man", "x": 820, "o": {"robe": "#2f7f78", "talk": 1}},
        {"k": "house", "x": 780, "y": 1430, "w": 260, "h": 300}]},
    "walk": {"bg": "valley", "main": 540, "side": 780, "cast": [
        {"k": "palm", "x": 120, "y": 1500, "s": 0.9},
        {"k": "man", "x": 420, "o": {"robe": "#2f7f78", "from": -200}},
        {"k": "man", "x": 600, "o": {"robe": "#8a4a6b", "from": -400}},
        {"k": "man", "x": 780, "o": {"robe": "#3f5f9a", "from": -600, "stick": 1}}]},
}

DEFAULT = {"bg": "dawn", "main": 540, "side": 540, "cast": [
    {"k": "man", "x": 540, "o": {"robe": "#3f5f9a", "talk": 1}}]}

# كلمات بتحدد المشهد مهما كان فيه كلمات تانية (الدرس مش «مال» مثلاً)
PRIORITY = ("درس", "خاتمة", "دعاء", "فرج", "اللهم")

# لو مشهدين ورا بعض طلعوا نفس التركيبة، بنبدّل بواحدة قريبة عشان مايتكررش
ALTERNATES = {
    "cave": ("cave", "mountain", "night", "door"),
    "mountain": ("mountain", "cave", "night", "walk"),
    "gather": ("gather", "crowd", "door", "market"),
    "walk": ("walk", "crowd", "water", "market", "door"),
    "herd": ("herd", "walk", "water", "light", "market"),
    "light": ("light", "night", "gather", "door"),
    "night": ("night", "cave", "light", "mountain"),
    "water": ("water", "walk", "cave", "market"),
    "door": ("door", "gather", "crowd", "market"),
    "market": ("market", "crowd", "door", "walk"),
    "crowd": ("crowd", "gather", "market", "door", "walk"),
}

RECENT = 3

_WS = re.compile(r"\s+")


def beat(heading, lines):
    """اسم التركيبة المناسبة لقسم: أول كلمة مفتاحية، وإلا walk."""
    text = _WS.sub(" ", " ".join([str(heading or "")] + [str(x) for x in (lines or [])]))
    for k in PRIORITY:
        if k in text:
            return "light"
    for name, keys in BEATS:
        for k in keys:
            if k in text:
                return name
    return "walk"


def spec_for(heading, lines):
    return SPECS.get(beat(heading, lines), DEFAULT)


def beats_for(doc):
    """اسم التركيبة لكل قسم، مع تبديل لما اتكرر قريب (آخر RECENT أقسام).

    القاعدة القديمة كانت بتمنع التكرار المتتالي بس، فكانت اللقطات بتلف في دورة
    قصيرة (مشي/قوم/مال/مشي/قوم/مال) وده اللي بيتقرأ على الشاشة كأنه لقطة واحدة
    مكررة. دلوقتي بنمنع أي تكرار داخل نافذة RECENT أقسام.
    """
    recent = []
    out = []
    for head, lines in doc.sections:
        name = beat(head, lines)
        if name in recent:
            alts = ALTERNATES.get(name) or (name,)
            for cand in alts:
                if cand not in recent:
                    name = cand
                    break
        out.append(name)
        recent.append(name)
        recent = recent[-RECENT:]
    return out


def specs_for(doc):
    """قايمة specs بنفس ترتيب أقسام المستند."""
    return [SPECS.get(n, DEFAULT) for n in beats_for(doc)]
