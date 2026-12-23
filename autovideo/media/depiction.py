"""حظر تصوير الأنبياء والصحابة في أي برومبت صورة أو استعلام بحث.

الفيديو عن سيرة النبي ﷺ بيتبني بصور رمزية: مكان، حيوان، ضوء، أداة. الاسم في
البرومبت (زي «Prophet Muhammad and Animal Mercy») كان بيخلي الموديل مطالب
يرسمه، وده مش عيب جودة، ده محتوى يوقف القناة (تشغيل #37).
"""
import re

from autovideo import config

# أسماء ومنصبات دينية ماينفعش تظهر في برومبت صورة ولا في استعلام ستوك.
# العربي بيتقارن كجزء من النص (الصيغ بتختلف بال prefixes واللاحقات)، والإنجليزي
# بكلمة كاملة، عشان «primary» مايتحسبش «Mary» و«a lot of sand» مايتحسبش «Lot».
SACRED_AR = (
    # منصبات عامة
    "محمد", "النبي", "الرسول", "رسول الله", "ﷺ", "نبي", "أنبياء", "الأنبياء",
    "صحابي", "صحابة", "الصحابة", "أبو بكر", "عمر بن", "عثمان بن", "علي بن",
    "الخليفة", "خلفاء", "الخلفاء", "جبريل", "ملاك", "ملائكة", "الملائكة",
    # أنبياء
    "آدم", "إدريس", "نوح", "هود", "صالح", "لوط", "شعيب", "أيوب", "زكريا",
    "يحيى", "إلياس", "اليسع", "ذو الكفل", "داود", "سليمان", "يونس", "عيسى",
    "موسى", "إبراهيم", "إسماعيل", "إسحاق", "يعقوب", "يوسف", "مريم",
    # شخصيات دينية متنازع على تقديسها - القناة بتعاملها زي الأنبياء
    "ذو القرنين", "ذوالقرنين", "لقمان", "الخضر", "أصحاب الكهف", "أهل الكهف",
    "مؤمن آل يس", "حبيب النجار", "ملكة سبأ", "بلقيس", "طالوت", "جالوت",
    "هاروت", "ماروت", "أصحاب الفيل", "أبرهة", "أصحاب الأخدود", "عزير",
)

SACRED_EN = (
    "prophet", "prophets", "muhammad", "mohammed", "messenger", "messengers",
    "companion", "companions", "caliph", "caliphs", "angel", "angels",
    # أنبياء
    "adam", "idris", "noah", "hud", "salih", "shuayb", "zakariya", "yahya",
    "elias", "elisha", "david", "solomon", "jonah", "jesus", "moses",
    "abraham", "ishmael", "isaac", "jacob", "joseph", "mary",
    # شخصيات دينية متنازع على تقديسها
    "dhu al-qarnayn", "dhul-qarnayn", "dhul qarnayn", "zulqarnain",
    "luqman", "lokman", "al-khidr", "khidr", "al khidr",
    "people of the cave", "companions of the cave", "seven sleepers",
    "believer of ya-sin", "habib al-najjar", "queen of sheba", "sheba",
    "bilqis", "talut", "jalut", "saul", "goliath", "harut", "marut",
    "people of the elephant", "ashab al-fil", "abraha",
    "companions of the pit",
)

# توافق: القايمة المجمّعة
SACRED_TERMS = SACRED_AR + SACRED_EN

_EN_RE = None


def _en_re():
    """تعبير إنجليزي بكلمة كاملة (مش جزء من كلمة)."""
    global _EN_RE
    if _EN_RE is None:
        parts = sorted({re.escape(t) for t in SACRED_EN}, key=len, reverse=True)
        _EN_RE = re.compile(r"(?<![a-z])(?:%s)(?![a-z])" % "|".join(parts), re.I)
    return _EN_RE


# كلمات بشرية: المشهد بيتحوّل لمنظر عام بدل شخص. الكلمات القصيرة بتتقارن
# ككلمة كاملة (man) عشان «manuscript» و«handmade» مايترفضوش بالغلط.
PEOPLE_WORDS = {
    "person", "persons", "people", "human", "humans", "man", "men", "woman",
    "women", "child", "children", "boy", "girl", "boys", "girls", "crowd",
    "crowds", "family", "families", "pilgrim", "pilgrims", "merchant",
    "merchants", "soldier", "soldiers", "warrior", "warriors", "farmer",
    "farmers", "shepherd", "shepherds", "monk", "monks", "priest", "priests",
    "figure", "figures", "face", "faces", "hands", "hand", "travelers",
    "travellers", "worshippers", "worshipers",
}
PEOPLE_AR = ("رجل", "رجال", "امرأة", "نساء", "شخص", "أشخاص", "الناس", "طفل",
             "أطفال", "قوم", "حشد", "تاجر", "جندي", "فلاح", "راعي", "حاج",
             "الحجاج", "وجه", "وجوه", "أيدي")

DEFAULT_NEUTRAL_ANCHOR = ("Arabian desert village at dawn, old stone buildings, "
                          "palm trees, animals and everyday objects, natural light")


def _hay(text):
    return " ".join(str(text or "").split()).lower()


def sacred_term(text):
    """أول اسم/منصب ديني في النص زي ما هو مكتوب، أو "" لو مفيش."""
    low = _hay(text)
    for term in SACRED_AR:
        if term in low:
            return term
    m = _en_re().search(str(text or ""))
    return m.group(0) if m else ""


def has_people(text):
    """هل الوصف بيطلب شخص أو ناس؟"""
    low = _hay(text)
    if set(re.findall(r"[a-z]+", low)) & PEOPLE_WORDS:
        return True
    return any(t in low for t in PEOPLE_AR)


def neutral_anchor(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    return str(cfg.get("image_neutral_anchor") or DEFAULT_NEUTRAL_ANCHOR)


def safe_anchor(topic="", topic_en="", scenes=None, cfg=None, log=print):
    """المرساة: اسم الموضوع لو آمن، وإلا مرساة محايدة بلا أسماء ولا أشخاص."""
    blob = " ".join([str(topic or ""), str(topic_en or "")]
                    + [str((s or {}).get("narration") or "") for s in (scenes or [])])
    term = sacred_term(blob)
    if term:
        anchor = neutral_anchor(cfg)
        log("IMAGE anchor: topic names %s, using neutral anchor %r" % (term, anchor))
        return anchor
    if str(topic_en or "").strip():
        return ("%s. Same region and the same climate and season as the narration"
                % str(topic_en).strip())
    return neutral_anchor(cfg)


def strip_names(text):
    """يشيل الأسماء المقدسة من وصف/استعلام بدل ما نرفض المشهد كله."""
    out = str(text or "")
    for term in SACRED_AR:
        out = re.sub(re.escape(term), " ", out, flags=re.I)
    out = _en_re().sub(" ", out)
    return " ".join(out.split()).strip(" ,.;:-")


def setting_only(scene, cfg=None):
    """وصف بديل لمشهد فيه أشخاص: منظر عام للمكان والأشياء، بلا بشر."""
    scene = scene or {}
    for key in ("search_query", "image_prompt"):
        cand = strip_names(scene.get(key) or "")
        if cand and not has_people(cand):
            return cand
    return neutral_anchor(cfg)


def safe_description(scene, cfg=None, log=print):
    """وصف المشهد النهائي للصورة: بلا أسماء مقدسة وبلا أشخاص.

    لو الوصف نفسه بيطلب شخص، بنستبدله بمنظر عام (لقطة واسعة للمكان)، لأن
    «no people» في آخر البرومبت مش كفاية قصاد وصف بيقول «a person petting a cat».
    """
    raw = " ".join(str((scene or {}).get("image_prompt") or "").split())
    cleaned = strip_names(raw)
    if cleaned != raw:
        log("IMAGE prompt: removed a sacred name from the scene description")
    if cleaned and has_people(cleaned):
        alt = setting_only(scene, cfg)
        log("IMAGE prompt: description mentions a person, using a wide setting instead (%r)"
            % alt)
        return alt
    return cleaned


def safe_query(scene, cfg=None, log=print):
    """استعلام البحث (ستوك/ويكيميديا/بيكسابي): بلا أسماء مقدسة وبلا أشخاص."""
    scene = scene or {}
    raw = scene.get("search_query") or str(scene.get("image_prompt") or "").split(",")[0]
    cleaned = strip_names(raw)
    if cleaned != str(raw or "").strip():
        log("IMAGE query: removed a sacred name from the search query")
    if not cleaned or has_people(cleaned):
        alt = setting_only(scene, cfg)
        if alt != cleaned:
            log("IMAGE query: %r is not usable for a search, using %r"
                % (str(raw or "")[:60], alt))
        return alt
    return cleaned
