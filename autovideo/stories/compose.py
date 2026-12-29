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
    ("sea", ("بحر", "سفينه", "سفينة", "شاطئ", "موج", "غرق")),
    ("fire", ("اخدود", "أخدود", "نار", "حريق", "وقود", "لهب")),
    ("monastery", ("راهب", "صومعه", "صومعة", "دير", "عباده")),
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
    "mountain": {"bg": "dusk", "main": 700, "side": 300, "cast": []},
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

SPECS.update({
    # قصر الملك: عرش + ملك بتاج + اللي جنبه
    "throne": {"bg": "village", "main": 340, "side": 760, "cast": [
        {"k": "house", "x": 900, "y": 1430, "w": 180, "h": 300},
        {"k": "throne", "x": 300, "y": 1700, "s": 1.15},
        {"k": "man", "x": 300, "o": {"robe": "#8a4a6b", "rich": 1}},
        {"k": "crown", "x": 300, "y": 1320, "s": 1.1},
        {"k": "man", "x": 780, "o": {"robe": "#3f5f9a", "stick": 1}}]},
    # صومعة الراهب: بناء صغير + راهب + غلام صغير
    "monastery": {"bg": "dawn", "main": 860, "side": 420, "cast": [
        {"k": "house", "x": 760, "y": 1450, "w": 220, "h": 210},
        {"k": "elder", "x": 520, "y": 1700, "o": {"robe": "#6b5a8a"}},
        {"k": "man", "x": 420, "o": {"robe": "#2f7f78", "s": 0.8}}]},
    # البحر: موج + سفينة + غلام على الشاطئ
    "sea": {"bg": "valley", "main": 540, "side": 300, "person_y": 1330, "cast": [
        {"k": "sea", "x": 540, "y": 1560},
        {"k": "boat", "x": 620, "y": 1540, "s": 1.0},
        {"k": "man", "x": 260, "o": {"robe": "#2f7f78", "s": 0.85}}]},
    # الأخدود والنار: حفرة نار + ملك + ناس
    "fire": {"bg": "village", "main": 540, "side": 300, "cast": [
        {"k": "fire", "x": 540, "y": 1545, "s": 0.95},
        {"k": "man", "x": 240, "o": {"robe": "#8a4a6b", "rich": 1}},
        {"k": "crown", "x": 240, "y": 1320, "s": 1.0},
        {"k": "man", "x": 850, "o": {"robe": "#3f5f9a"}}]},
    # الدابة العظيمة اللي حبست الطريق: حيوان كبير + الغلام
    "beast": {"bg": "valley", "main": 300, "side": 560, "cast": [
        {"k": "beast", "kind": "camel", "x": 660, "y": 1850, "s": 2.6},
        {"k": "man", "x": 260, "o": {"robe": "#2f7f78", "s": 0.78}}]},
    # الطريق: غلام ماشي لغاية الصومعة
    "path": {"bg": "valley", "main": 540, "side": 820, "cast": [
        {"k": "palm", "x": 120, "y": 1520, "s": 0.9},
        {"k": "man", "x": 420, "o": {"robe": "#2f7f78", "s": 0.8}},
        {"k": "house", "x": 820, "y": 1450, "w": 200, "h": 190}]},
})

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


_DIAC = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")


def _norm(text):
    """نص عربي بلا تشكيل ولا تطويل، موحّد الحروف — عشان الكلمات المفتاحية تلقط."""
    t = _DIAC.sub("", str(text or ""))
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))
    return _WS.sub(" ", t)

RECENT = 3

_WS = re.compile(r"\s+")


SCENE_TAG = re.compile(r"\[([a-z_]+)\]")


def beat(heading, lines):
    """اسم التركيبة المناسبة لقسم: تاج صريح في العنوان، وإلا كلمات مفتاحية."""
    m = SCENE_TAG.search(str(heading or ""))
    if m and m.group(1) in SPECS:
        return m.group(1)
    text = _norm(" ".join([str(heading or "")] + [str(x) for x in (lines or [])]))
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

# ===== مطابقة المشهد لكلام السطر =====
# عبود (٢٨ ديسمبر ٢٠٢٦): «المشهد مش مطابق للنص — مفيش شخصية أصلًا في الصورة»،
# و«أي مشهد مفيهوش الشخصية اللي النص بيذكرها = مرفوض».
# القاعدة هنا: عدد الأشخاص وعلاماتهم بيتحددوا من كلام القسم نفسه، وأي تراكب
# بين شخصية وبيت بيتمنع بحساب مساحة البيت.

AR_NUMBERS = {
    "واحد": 1, "وحده": 1, "رجل": 1, "امرأة": 1, "امراه": 1, "شيخ": 1, "فتى": 1,
    "اثنان": 2, "اثنين": 2, "رجلان": 2, "رجلين": 2, "زوجان": 2,
    "ثلاثة": 3, "ثلاث": 3, "ثلاثه": 3, "ثلاثةُ": 3,
    "أربعة": 4, "اربعة": 4, "أربع": 4,
    "خمسة": 5, "خمس": 5, "ستة": 6, "سبعة": 7, "ثمانية": 8, "تسعة": 9, "عشرة": 10,
}

PERSON_WORDS = ("رجل", "رجال", "امرأة", "امراه", "شيخ", "فتية", "فتى", "نفر",
                "قوم", "ملك", "صاحب", "صاحبان", "أخوان", "اخوان", "أبوان",
                "الملك", "الرجل", "المرأة", "الثلاثة", "شخص", "رجلين", "رجلان")

KING_WORDS = ("ملك", "الملك", "ملكٌ", "سلطان", "أمير")

# شخصيات بتتسمى في النص → كل واحدة = شخص في المشهد (عبود: «أي مشهد مفيهوش
# الشخصية اللي النص بيذكرها = مرفوض»).
NAMED_PEOPLE = (
    ("غلام", "boy"), ("صبي", "boy"), ("صبيّ", "boy"), ("فتى", "boy"),
    ("راهب", "monk"), ("ساحر", "sorcerer"), ("ملك", "king"),
    ("أعمى", "blind"), ("اعمى", "blind"), ("عمى", "blind"),
    ("أعمي", "blind"), ("اعمي", "blind"), ("عمي", "blind"),
    ("أبرص", "leper"), ("ابرص", "leper"), ("برص", "leper"),
    ("امرأة", "woman"), ("امراه", "woman"),
)

ROBES = ("#2f7f78", "#8a4a6b", "#3f5f9a", "#6b5a8a", "#a0603c")


def people_in(text):
    """(عدد الأشخاص المذكورين، فيه ملك؟) من كلام القسم."""
    raw = str(text or "")
    t = _norm(raw)
    # مَلِك (حاكم) ≠ مَلَك (ملاك): التشكيل بيفرّق، فبنفحص النص الخام
    king = any(k in t for k in KING_WORDS) and ("مَلَك" not in raw and "مَلَكُ" not in raw)
    count = 0
    for w, n in AR_NUMBERS.items():
        if w in t:
            count = max(count, n)
    named = {key for tok, key in NAMED_PEOPLE if tok in t}
    count = max(count, len(named))
    if count == 0:
        count = 1  # مفيش مشهد فاضي: لازم تبقى فيه شخصية على الأقل
    mentions = any(k in t for k in PERSON_WORDS)
    if mentions and count == 0:
        count = 1
    if king:
        count = max(count, 1)
    return min(count, 4), king


def _house_spans(cast):
    """المسافات اللي بياخدها كل بيت في المشهد (x..x+w)."""
    return [(float(it.get("x", 0)), float(it.get("x", 0)) + float(it.get("w", 220)))
            for it in cast if it.get("k") == "house"]


def _free_spots(cast, half=90.0, lo=60.0, hi=1030.0):
    """الفواصل الفاضية في المشهد بعد استبعاد البيوت (بهامش نص عرض الشخصية)."""
    spans = sorted(_house_spans(cast))
    free, cur = [], lo
    for a, b in spans:
        if a - half > cur:
            free.append((cur, a - half))
        cur = max(cur, b + half)
    if cur < hi:
        free.append((cur, hi))
    return free


def _safe_x(x, cast, half=90.0, taken=None):
    """أقرب مكان آمن لشخصية: مش جوه بيت ومش فوق شخصية تانية."""
    free = _free_spots(cast, half)
    if not free:
        return float(x)
    taken = list(taken or [])

    def ok(cx):
        return any(a <= cx <= b for a, b in free) and all(abs(cx - t) >= 2 * half for t in taken)

    if ok(x):
        return float(x)
    best, best_d = None, 1e9
    for a, b in free:
        for cand in (a + half, b - half, (a + b) / 2.0):
            if ok(cand) and abs(cand - x) < best_d:
                best, best_d = cand, abs(cand - x)
    if best is not None:
        return float(best)
    # مفيش مكان فاضي بعيد عن الشخصيات: الأولوية إنه مايبقاش جوه بيت
    for a, b in free:
        for cand in (b - half, a + half):
            if any(a2 <= cand <= b2 for a2, b2 in free):
                return float(cand)
    return float(x)


def _spread(cast, count, half=100.0, gap=185, lo=110, hi=980):
    """count مكان موزّع على عرض الكادر، مش فوق بيوت ومش فوق بعض."""
    free = _free_spots(cast, half, lo, hi)

    def free_at(x):
        return any(a <= x <= b for a, b in free)

    out = []
    span = hi - lo
    for k in range(count):
        want = lo + span * (k + 0.5) / float(count)
        for d in range(0, 760, 20):
            hit = None
            for cand in ((want - d), (want + d)):
                if lo <= cand <= hi and free_at(cand) and \
                        all(abs(cand - o) >= gap * 0.9 for o in out):
                    hit = cand
                    break
            if hit is not None:
                out.append(round(hit, 1))
                break
    if len(out) < count and gap > 150:
        return _spread(cast, count, half, gap - 20.0, lo, hi)
    return out


ROLES = {
    "king":     {"robe": "#5b3f8a", "s": 1.35, "rich": 1, "crown": 1},
    "sorcerer": {"robe": "#8a4a6b", "s": 1.30, "hat": 1, "stick": 1},
    "monk":     {"robe": "#6b5a8a", "s": 1.15, "stick": 1},
    "boy":      {"robe": "#2f7f78", "s": 0.78, "beard": 0},
    "blind":    {"robe": "#7a6a4a", "s": 1.20, "blind": 1, "stick": 1},
    "leper":    {"robe": "#a0603c", "s": 1.20, "spots": 1},
    "woman":    {"robe": "#b06a8a", "s": 1.20, "beard": 0},
    "man":      {"robe": "#3f5f9a", "s": 1.30},
}

ROLE_TOKENS = (
    ("غلام", "boy"), ("صبي", "boy"), ("صبيّ", "boy"), ("فتى", "boy"),
    ("راهب", "monk"), ("ساحر", "sorcerer"), ("ملك", "king"),
    ("أعمى", "blind"), ("اعمى", "blind"), ("عمى", "blind"),
    ("أعمي", "blind"), ("اعمي", "blind"), ("عمي", "blind"),
    ("أبرص", "leper"), ("ابرص", "leper"), ("برص", "leper"),
    ("امرأة", "woman"), ("امراه", "woman"), ("امرأه", "woman"),
)


def roles_in(text):
    """أدوار الشخصيات المذكورة في النص، بترتيب ظهورها."""
    t = _norm(text)
    hits = []
    for tok, role in ROLE_TOKENS:
        i = t.find(tok)
        if i >= 0 and role not in [r for _, r in hits]:
            hits.append((i, role))
    hits.sort()
    return [r for _, r in hits]


def _crowny(x, y, s=1.0):
    """تاج بسيط فوق راس الشخصية لما النص يقول «ملك»."""
    return {"k": "crown", "x": x, "y": y, "s": s}


def adapt_spec(spec, heading, lines, extra_roles=None):
    """يظبط تركيبة القسم على كلامه: عدد الأشخاص، التاج، ومنع التراكب."""
    text = " ".join([str(heading or "")] + [str(x) for x in (lines or [])])
    count, king = people_in(text)
    cast = [dict(it) for it in (spec.get("cast") or [])]
    if count:
        cast = [it for it in cast if it.get("k") not in ("man", "elder", "crown")]
        py = spec.get("person_y") or 1650
        roles = list(extra_roles or []) + [r for r in (roles_in(text) or []) if r not in (extra_roles or [])]
        if not roles:
            roles = ["man"]
        while len(roles) < count:
            roles.append("man")
        placed = _spread(cast, len(roles))
        for i, x in enumerate(placed):
            role = roles[i] if i < len(roles) else "man"
            look = dict(ROLES.get(role, ROLES["man"]))
            if role == "man":
                look["robe"] = ["#3f5f9a", "#6b5a8a", "#7a6a4a", "#4a7a6a"][i % 4]
            look["talk"] = 1 if i == 0 else 0
            look["y"] = py
            sc = float(look.get("s", 1.3))
            cast.append({"k": "man", "x": x, "y": py, "o": look})
            if look.get("crown"):
                cast.append(_crowny(x, py - 290 * sc - 16, 0.9 if sc < 1.2 else 1.05))
    # تنضيف أماكن أي شخصية حتى لو النص مذكرش عدد (منع التراكب مع البيوت)
    cleaned, placed = [], []
    for it in cast:
        if it.get("k") in ("man", "elder"):
            it = dict(it)
            it["x"] = _safe_x(float(it.get("x", 540)), cast, taken=placed)
            placed.append(it["x"])
        cleaned.append(it)
    out = dict(spec)
    out["cast"] = cleaned
    out["people"] = count
    out["king"] = bool(king)
    return out


def spec_for_lines(heading, lines):
    """التركيبة النهائية لقسم: من الكلمات المفتاحية، ومظبوطة على كلامه."""
    base = SPECS.get(beat(heading, lines), DEFAULT)
    return adapt_spec(base, heading, lines)


def specs_for_lines(doc, names=None):
    """قايمة specs بنفس ترتيب الأقسام، كل واحد مظبوط على كلام قسمه."""
    out = []
    for i, (head, lines) in enumerate(doc.sections):
        name = (names[i] if names and i < len(names) else None) or beat(head, lines)
        out.append(adapt_spec(SPECS.get(name, DEFAULT), head, lines))
    return out

_SPEECH = __import__("re").compile(r"^(و?قال|و?قالت|ف?قال|و?أمر|ف?أمر|و?أمرت|و?نادى)\b")


def specs_for_each_line(doc, names=None):
    """زي specs_for_lines، بس كل سطر واخد مشهده الخاص.

    عبود (٢٨ ديسمبر ٢٠٢٦): «سطر = مشهد لما القسم فيه أكتر من سطر».
    القسم اللي فيه سطر واحد بيرجع spec واحد زي الأول.
    """
    out = []
    for i, (head, lines) in enumerate(doc.sections):
        name = (names[i] if names and i < len(names) else None) or beat(head, lines)
        base = SPECS.get(name, DEFAULT)
        sec_roles = roles_in(" ".join([str(head or "")] + [str(x) for x in (lines or [])]))
        if len(lines) <= 1:
            out.append(adapt_spec(base, head, lines))
            continue
        per = []
        for ln in lines:
            extra = None
            if "king" in sec_roles and "king" not in roles_in(ln) and _SPEECH.search(_norm(ln)):
                extra = ["king"]   # المتكلم ملك حتى لو السطر مش بيقول «ملك»
            _ln = _norm(ln)
            lr = roles_in(ln)
            if ("الناس" in _ln or "جاؤوا" in _ln) and "حبست" not in _ln and "دابة" not in _ln:
                extra = (extra or []) + ["man", "man", "man", "man"]
            if not lr and "boy" in sec_roles:
                extra = (extra or []) + ["boy"]
            if "blind" in sec_roles and "blind" not in lr:
                extra = (extra or []) + ["blind"]
            if "woman" in sec_roles and "woman" not in lr and (not lr or "boy" in lr):
                extra = (extra or []) + ["woman"]
            per.append(adapt_spec(base, head, [ln], extra_roles=extra))
        out.append(per)
    return out


def scene_problems(doc, specs):
    """عيوب مطابقة المشهد لكلام القسم: شخصية ناقصة أو شخصية جوه بيت."""
    bad = []
    for i, (head, lines) in enumerate(doc.sections, 1):
        text = " ".join([str(head or "")] + [str(x) for x in (lines or [])])
        count, _king = people_in(text)
        spec = specs[i - 1] if specs and i <= len(specs) else DEFAULT
        cast = spec.get("cast") or []
        men = [it for it in cast if it.get("k") in ("man", "elder")]
        if count and not men:
            bad.append("قسم %d: النص بيذكر %d شخص والمشهد مفيهوش حد" % (i, count))
        spans = _house_spans(cast)
        for it in men:
            x = float(it.get("x", 0))
            if any(lo - 40 < x < hi + 40 for lo, hi in spans):
                bad.append("قسم %d: شخصية على x=%d جوه بيت" % (i, int(x)))
    return bad


def assert_scenes_match(doc, specs):
    """بيرمي StoryBlocked لو مشهد مش مطابق — الحلقة تقف مش تتنشر."""
    from autovideo.stories import scriptdoc as _sd
    problems = scene_problems(doc, specs)
    if problems:
        raise _sd.StoryBlocked("مشاهد مش مطابقة للنص: " + " | ".join(problems[:4]))
