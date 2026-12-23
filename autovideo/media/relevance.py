"""مطابقة الميديا مع المشهد نفسه: موضوعه، تاجات المرشح، ونوعه.

الحالة اللي بيمنعها: مشهد عن راجل بيضحّك الناس اتحطّت عليه صورة «ميركاتس»،
ومشهد عن أصحاب الكهف اتحطّت عليه كورة منصهرة. السبب إن أول نتيجة بحث كانت
بتتاخد زي ما هي، من غير أي مطابقة مع موضوع المشهد.
"""
import re

from autovideo.media import depiction

# كلمات مابتفرقش: موجودة في كل استعلام وفي كل تاج، فمش دليل على مطابقة
GENERIC = {
    "the", "and", "with", "from", "that", "this", "for", "into", "over", "under",
    "view", "scene", "shot", "video", "footage", "clip", "aerial", "close",
    "background", "photo", "image", "picture", "stock", "wallpaper", "style",
    "nature", "natural", "history", "historic", "science", "landscape", "ancient",
    "old", "beautiful", "amazing", "detail", "wide", "high", "quality", "free",
    "dark", "light", "color", "colour", "abstract", "concept", "creative",
}

ANIMALS = {
    "animal", "animals", "wildlife", "meerkat", "meerkats", "lion", "lions",
    "tiger", "cat", "cats", "kitten", "dog", "dogs", "puppy", "bird", "birds",
    "monkey", "monkeys", "ape", "horse", "horses", "camel", "camels", "cow",
    "cows", "goat", "goats", "sheep", "elephant", "elephants", "wolf", "wolves",
    "fox", "bear", "deer", "rabbit", "mouse", "mice", "snake", "fish", "shark",
    "whale", "dolphin", "insect", "spider", "bee", "butterfly", "penguin",
    "eagle", "owl", "falcon", "parrot", "zebra", "giraffe", "rhino", "leopard",
    "cheetah", "hyena", "scorpion", "lizard", "turtle", "frog", "rat", "squirrel",
}

CARTOON = {
    "cartoon", "cartoons", "animation", "animated", "illustration", "illustrated",
    "drawing", "sketch", "clipart", "anime", "manga", "comic", "toon", "render",
    "rendering", "3d", "cgi", "vector", "flat", "emoji", "icon", "logo",
    "painting", "watercolor", "artwork",
}

# ناس: من depiction عشان القايمة تفضل واحدة في المشروع
PEOPLE = set(depiction.PEOPLE_WORDS or ())


def terms(text):
    """كلمات دالة من نص: بلا حروف صغيرة/كلمات عامة، والجمع يتوحّد."""
    out = set()
    for w in re.findall(r"[a-z]{3,}", str(text or "").lower()):
        if w in GENERIC:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


def scene_text(scene):
    scene = scene or {}
    return " ".join(str(scene.get(k) or "")
                    for k in ("search_query", "image_prompt", "narration", "tts")).lower()


def subject_terms(scene):
    """موضوع المشهد: اللي هو بيتكلم عنه، مش أي كلمة عدّت في التعليق."""
    scene = scene or {}
    subject = terms(scene.get("search_query"))
    if not subject:
        subject = terms(str(scene.get("image_prompt") or "").split(",")[0])
    return subject


def score(scene, tags="", title=""):
    """{"score", "overlap", "reject"}: المرشح يستاهل المشهد ده ولا لأ.

    reject = سبب الرفض (نص)، و"" معناها إن المرشح مقبول.
    """
    subject = subject_terms(scene)
    cand = terms(tags) | terms(title)
    scene_words = terms(scene_text(scene))
    overlap = sorted(cand & subject)
    out = {"score": 0, "overlap": overlap, "reject": ""}

    if not overlap:
        out["reject"] = "no overlap with the scene subject (%s)" % (
            ", ".join(sorted(subject)[:4]) or "no subject")
        return out

    animal = sorted(cand & ANIMALS)
    if animal and not (set(animal) & scene_words):
        out["reject"] = "animal in a scene that has none (%s)" % ", ".join(animal[:3])
        return out

    people = sorted(cand & PEOPLE)
    if people and not depiction.has_people(scene_text(scene)):
        out["reject"] = "people in a scene that has none (%s)" % ", ".join(people[:3])
        return out

    toon = sorted(cand & CARTOON)
    if toon and not (set(toon) & scene_words):
        out["reject"] = "cartoon/illustration in a documentary scene (%s)" % ", ".join(toon[:3])
        return out

    out["score"] = 3 * len(overlap)
    phrase = " ".join(str((scene or {}).get("search_query") or "").lower().split())
    hay = (str(tags or "") + " " + str(title or "")).lower()
    if phrase and phrase in hay:
        out["score"] += 2
    return out


def neutral_prompt(cfg=None):
    """برومبت محايد للمكان: صورة تنفع لأي مشهد في القناة، بلا موضوع غلط."""
    return depiction.neutral_anchor(cfg)
