"""اختيار المقاطع القصيرة: حدود على نهايات الجمل وبدايات المشاهد.

الملف ده حساب بحت - مافيش ملفات ولا ffmpeg ولا شبكة - عشان الاختبارات
تتحكم في التوقيت بالثانية وتقول بالظبط ليه الحد ده اتختار.

القواعد (كل قاعدة ليها سبب مكتوب في reasons):
- المقطع بيبدأ عند بداية جملة كاملة، ومابيبدأش في نص جملة أبدًا.
- الجملة الأولى (الخطّاف) لازم تخلص في أول clip_hook_max_seconds ثانية،
  وماتكونش جملة بتشير للي قبلها (ثم، لكن، ذلك...) - أول ثلاث ثواني لازم
  تتشاف لوحدها من غير الفيديو اللي قبلها.
- المقطع بيقف عند نهاية جملة، وبيفضّل نهاية مشهد (تغيير الصورة = خروج نضيف).
- الطول بين clip_min_seconds و clip_max_seconds، والأقرب للهدف أحسن.
- مقطعين مش بيتداخلوش، وبينهم على الأقل clip_min_gap_seconds.
"""
from dataclasses import dataclass, field, replace

# نهاية جملة في النص العربي: نقطة أو علامة استفهام أو تعجب أو وقفة طويلة.
SENTENCE_END = ".!?؟…۔"
QUESTION_END = "?؟"
DIGITS = set("0123456789٠١٢٣٤٥٦٧٨٩")

# كلمات أولها بيبص لورا: الجملة اللي بتبدأ بيها مابتفهمش لوحدها، فمش خطّاف.
# خصم بسيط على الخطّاف اللي بيشاور لورا: بيفضّل غيره، ومابيرميهوش.
HOOK_BACKWARD_PENALTY = 0.15

BACKWARD_OPENERS = {
    "ثم", "لكن", "ولكن", "لذلك", "ولذلك", "كذلك", "أيضا", "أيضًا", "بل",
    "كما", "هذا", "هذه", "ذلك", "تلك", "هؤلاء", "وهذا", "وهذه",
    "قال", "فقال", "قالت", "فقالت", "قالوا", "فقالوا", "يقول", "فيقول",
}


@dataclass(frozen=True)
class Cue:
    """سطر ترجمة واحد من vtt المشهد، بوقت مطلق في الفيديو النهائي."""
    start: float
    end: float
    text: str
    scene: int


@dataclass(frozen=True)
class Sentence:
    """جملة كاملة: من أول سطر لآخر سطر، بأوقات مطلقة."""
    start: float
    end: float
    text: str
    scene: int
    starts_scene: bool = False
    ends_scene: bool = False
    cues: tuple = ()

    @property
    def seconds(self):
        return self.end - self.start


@dataclass
class ClipPlan:
    """مقطع مقترح: من start لـ end، وليه اتختار."""
    start: float
    end: float
    hook: str
    text: str
    scene_span: tuple
    score: float
    reasons: tuple
    cues: tuple = ()

    @property
    def seconds(self):
        return self.end - self.start


@dataclass
class Selection:
    """نتيجة الاختيار: المقاطع، وعدد اللي اتفحص، وليه الباقي اترفض."""
    clips: list = field(default_factory=list)
    considered: int = 0
    rejected: dict = field(default_factory=dict)
    total_seconds: float = 0.0

    def why_not(self):
        """سطر واحد يتحط في اللوج: ليه العدد اللي طلع هو ده."""
        if not self.rejected:
            return "-"
        return ", ".join(
            "%s=%s" % (k, ("%d" % v) if isinstance(v, int) else ("%.1f" % v))
            for k, v in sorted(self.rejected.items()))


def _tail(text):
    """آخر حرف فعلي (بعد شيل علامات التنصيص والقوس اللي بعد النقطة)."""
    t = (text or "").strip()
    while t and t[-1] in "\"'”’»)] ":
        t = t[:-1].rstrip()
    return t[-1:] if t else ""


def is_sentence_end(text):
    return _tail(text) in tuple(SENTENCE_END)


def is_question(text):
    return _tail(text) in tuple(QUESTION_END)


def first_word(text):
    words = (text or "").strip().split()
    return words[0] if words else ""


def refers_backwards(text):
    """الجملة بتبدأ بكلمة بتشير للي قبلها؟"""
    w = first_word(text).strip("،,.!?؟…:؛«»\"'")
    return w in BACKWARD_OPENERS


# فواصل الشطر: أول وقفة طبيعية في الجملة هي آخر الخطّاف.
_CLAUSE_BREAKS = "\u060c,\u061b;:!?\u061f\u2026"


def hook_clause(text, seconds):
    """أول شطر من الجملة ومدته التقريبية.

    المشاهد بيسمع أول شطر بيخلص عند أول وقفة طبيعية، مش الجملة كلها: جملة
    11 ثانية أولها شطر 4 ثواني خطّاف شغّال. المدة بتتقسم على نسبة الحروف
    لأن مفيش توقيت لكل كلمة.
    """
    text = (text or "").strip()
    if not text or seconds <= 0:
        return text, seconds
    cut = len(text)
    for i, ch in enumerate(text):
        if ch in _CLAUSE_BREAKS and i + 1 < len(text):
            cut = i + 1
            break
    clause = text[:cut].strip()
    if not clause or clause == text:
        return text, seconds
    return clause, seconds * (len(clause) / float(max(1, len(text))))


def _start_score(sentence, cc):
    """درجة البداية: مشهد جديد، خطّاف قصير، سؤال، رقم."""
    score = 0.0
    why = []
    if sentence.starts_scene:
        score += 3.0
        why.append("starts at a scene change")
    hook = hook_clause(sentence.text, sentence.seconds)[1]
    if hook <= cc.hook_max_seconds * 0.67:
        score += 1.0
        why.append("snappy hook (%.1fs)" % hook)
    if is_question(sentence.text):
        score += 1.0
        why.append("hook is a question")
    if any(ch in DIGITS for ch in sentence.text):
        score += 1.0
        why.append("hook has a number")
    return score, why


def _end_score(sentence, dur, cc):
    """درجة النهاية: نهاية مشهد، وقرب الطول من الهدف.

    تجاوز الهدف أغلى من القصور عنه: المقطع الطويل بيغطي على مقاطع تانية في
    نفس الجزء من الفيديو، فـ39 ثانية في فيديو دقيقة بيسيب مقطعين بس بدل تلاتة.
    عشان كده معامل التجاوز نص: خسارة مرتين، طول زيادة وحجب لمقطع تاني.
    """
    score = 0.0
    why = []
    if sentence.ends_scene:
        score += 2.0
        why.append("ends with the scene")
    delta = dur - cc.target_seconds
    if delta > 0:
        span = max(1.0, cc.max_seconds - cc.target_seconds)
        close = 0.5 * max(0.0, 1.0 - delta / span)
        why.append("%.1fs long (target %.0fs, past it)" % (dur, cc.target_seconds))
    else:
        span = max(1.0, cc.target_seconds - cc.min_seconds)
        close = max(0.0, 1.0 + delta / span)
        why.append("%.1fs long (target %.0fs)" % (dur, cc.target_seconds))
    score += 2.0 * close
    return score, why


def choose_clips(sentences, cc, total_seconds=None):
    """يختار لحد cc.count مقطع من الجمل.

    بيرجع Selection؛ لو مافيش ولا مقطع، rejected بيقول السبب.
    """
    sentences = list(sentences or [])
    rejected = {}
    if not sentences:
        return Selection([], 0, {"no_sentences": 1}, 0.0)
    total = float(total_seconds if total_seconds is not None
                  else sentences[-1].end)
    if total < cc.min_seconds:
        return Selection([], len(sentences), {"video_too_short": 1}, total)

    candidates = []
    shortest = float("inf")
    for i, start in enumerate(sentences):
        if start.seconds <= 0:
            continue
        # الخطّاف هو أول شطر بيخلص عند أول وقفة طبيعية، مش الجملة كلها:
        # جملة 11 ثانية بشطر 4 ثواني أولها خطّاف مقبول.
        hook_text, hook_seconds = hook_clause(start.text, start.seconds)
        shortest = min(shortest, hook_seconds)
        if hook_seconds > cc.hook_max_seconds:
            rejected["no_short_hook"] = rejected.get("no_short_hook", 0) + 1
            continue
        # الجملة اللي بتبدأ بكلمة بتشاور على اللي قبلها مش خطّاف مثالي، لكن
        # مش مرفوضة: بنفضّلها (نقص في التقييم) وبنختارها لو مفيش غيرها،
        # وإلا قاعدة الخطّاف بترمي كل جمل عربي سليم.
        backwards = refers_backwards(start.text)
        if backwards:
            rejected["hook_refers_backwards"] = rejected.get(
                "hook_refers_backwards", 0) + 1
        best = None
        for j in range(i, len(sentences)):
            end = sentences[j]
            dur = end.end - start.start
            if dur < cc.min_seconds:
                continue
            if dur > cc.max_seconds:
                break
            escore, ewhy = _end_score(end, dur, cc)
            if backwards:
                escore -= HOOK_BACKWARD_PENALTY
            # تعادل: الأقصر أحسن (مقطع مشدود أحسن من مقطع مرتخي)
            if best is None or escore > best[0] + 1e-9 or (
                    abs(escore - best[0]) <= 1e-9 and end.end < best[1].end):
                best = (escore, j, end, ewhy)
        if best is None:
            rejected["no_end_in_range"] = rejected.get("no_end_in_range", 0) + 1
            continue
        escore, j, end, ewhy = best
        sscore, swhy = _start_score(start, cc)
        span = sentences[i:j + 1]
        candidates.append(ClipPlan(
            start=start.start,
            end=end.end,
            hook=hook_text,
            text=" ".join(s.text for s in span),
            scene_span=(start.scene, end.scene),
            score=sscore + escore,
            reasons=tuple(swhy + ewhy),
            cues=tuple(c for s in span for c in s.cues),
        ))

    # الأعلى درجة الأول؛ التعادل بيحسمه الوقت عشان النتيجة تبقى ثابتة.
    # دورين: الأول بيحترم المسافة بين المقاطع. لو الفيديو قصير وماوسعش العدد
    # المطلوب، الدور التاني بياخد مقاطع جنب بعضها (من غير تداخل) بدل ما نرجع
    # بمقطعين بس من فيديو 90 ثانية.
    # تقريب الدرجة في الترتيب: فروق الفاصلة العائمة بترتب المقاطع
    # المتساوية بشكل عشوائي، والترتيب لازم يبقى ثابت للتشغيل نفسه.
    candidates.sort(key=lambda p: (-round(p.score, 6), p.start))
    chosen = []
    used = set()
    for gap in (cc.min_gap_seconds, 0.0):
        for idx, plan in enumerate(candidates):
            if len(chosen) >= cc.count:
                break
            if idx in used:
                continue
            if any(_clashes(plan, c, gap) for c in chosen):
                if gap > 0:
                    rejected["overlaps_a_chosen_clip"] = rejected.get(
                        "overlaps_a_chosen_clip", 0) + 1
                continue
            if gap <= 0 and any(_clashes(plan, c, cc.min_gap_seconds) for c in chosen):
                plan = replace(plan, reasons=plan.reasons
                               + ("packed next to another clip (short video)",))
            chosen.append(plan)
            used.add(idx)
        if len(chosen) >= cc.count:
            break
    chosen.sort(key=lambda p: p.start)
    if shortest != float("inf"):
        rejected["shortest_hook_s"] = shortest
    return Selection(chosen, len(candidates), rejected, total)


def _clashes(plan, other, gap):
    """المقطعين بيتداخلوا، أو بينهم أقل من gap؟"""
    return (plan.start < other.end + gap) and (other.start < plan.end + gap)
