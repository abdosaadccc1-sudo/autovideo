"""كتابة السيناريو عبر Gemini: الموضوع، المشاهد، الوصف، والوسوم.

كل النداءات بترجع JSON، وكل رد مش على الشكل المطلوب بيترفض بدل ما يتحفظ.
"""
import json
import re
import time

import requests

from autovideo import config, errors
from autovideo.errors import GeminiTransientError, PermanentError, QuotaStop
from autovideo.media.text import word_recall
from autovideo.pipeline import pace
from autovideo.script import cta_guard, providers, religious, title_rules

PLACEHOLDER_KEY = "ضع_مفتاح_جيميني_الجديد_هنا"

# مهلة الانتظار بين محاولات نفس الموديل (ثواني): ٣ ثم ٨ ثم ٢٠، يعني ٤ محاولات
# و٣١ ثانية كحد أقصى للموديل الواحد. بعدها ننتقل للموديل اللي بعده في السلسلة.
RETRY_DELAYS = (3, 8, 20)

# هامش التدقيق الافتراضي: نسبة كلام بنكتبها زيادة عشان التدقيق لما يشيل حاجة
# النص يفضل طويل بما يكفي. بعد ما التدقيق بقى مايغيّرش غير المشاهد اللي فيها
# تعديل حقيقي، النقص بقى قريب من الصفر، فالهامش الكبير بقى بيكبّر الهدف بلا داعي.
DEFAULT_SHRINK_HEADROOM = 0.05

# أقصى نمو لمشهد في محاولة توسيع واحدة (script_expand_max_growth). الموديل
# كان بيرجع مشهد 18 كلمة 90 كلمة في محاولة واحدة، فالتوسيع كان بيعدّي الطول
# المطلوب بمرتين. القياس على الأكبر بين طول المشهد الحالي والكلمات المطلوبة،
# عشان الطلب الشرعي (18 -> 30) ما يترفضش.
DEFAULT_MAX_GROWTH = 0.5

# أرضية الكوتة: لو Gemini خلص كوتته (429) أثناء التوسيع، البناء بيكمل بالسكربت
# اللي معاه بدل ما يضيع التشغيل كله. بس لو اللي معاه مش قادر يملأ النسبة دي من
# المدة المطلوبة، الفيديو بيطلع ناقص بشكل واضح، فبنوقف برسالة صريحة بدل ما
# نعمل فيديو مكسور. نفس مقياس fact_check_min_fill اللي مرحلة الطول بتستخدمه.
DEFAULT_QUOTA_FILL = 0.80


def _max_growth(cfg):
    try:
        g = float(cfg.get("script_expand_max_growth", DEFAULT_MAX_GROWTH))
    except (TypeError, ValueError):
        g = DEFAULT_MAX_GROWTH
    return max(0.0, min(g, 3.0))


def _growth_limit(old_words, asked_words, growth):
    """أقصى عدد كلمات مقبول لمشهد بعد التوسيع."""
    base = max(int(old_words or 0), int(asked_words or 0))
    return max(1, int(round(base * (1.0 + growth))))


# آخر موديل نجح، والموديلات المستخدمة، وعدد النداءات اللي فشلت في التشغيل.
# بيتصفر مع كل محاولة فرض طول، وبيتطبع في سطر ملخص في الآخر.
_STATE = {"model": "", "models": [], "fails": 0, "quota": 0}


def last_model():
    return _STATE["model"]


def call_stats():
    return {"model": _STATE["model"], "models": list(_STATE["models"]),
            "fails": _STATE["fails"], "quota": _STATE.get("quota", 0),
            "roles": dict(_STATE.get("roles") or {})}


def reset_stats():
    providers.reset_down()
    _STATE["model"] = ""
    _STATE["models"] = []
    _STATE["fails"] = 0
    _STATE["quota"] = 0
    _STATE["roles"] = {}


def _note_model(model):
    _STATE["model"] = model
    if model not in _STATE["models"]:
        _STATE["models"].append(model)


def note_model(model, role=None):
    """يسجّل الموديل اللي أجاب فعلاً، من أي مزوّد، ولكل دور على حدة."""
    _note_model(model)
    role = str(role or "").strip()
    if role:
        _STATE.setdefault("roles", {})[role] = model


def role_models():
    """{الدور: الموديل اللي أجاب فيه} للتشغيل الحالي."""
    return dict(_STATE.get("roles") or {})


def for_role(role, cfg=None):
    """دالة نداء مربوطة بدور: نفس توقيع gemini_fn اللي كل المراحل بتستخدمه.

    الدور بيحدد المزوّد اللي يبدأ وموديل OpenRouter اللي يرد، واللوج بيقول
    الدور مع المزوّد والموديل. cfg بتتبعت مع كل نداء عشان إعدادات المرحلة
    هي اللي تتحكم، مش الإعدادات العامة بس.
    """
    def _call(prompt):
        return gemini(prompt, cfg=cfg, role=role)
    return _call


class _ModelMissing(Exception):
    """الموديل نفسه مش موجود عند جوجل (404): نجرب اللي بعده مش نوقف التشغيل."""


class _ModelQuota(Exception):
    """الموديل ده خلصت كوتته (429): نجرب اللي بعده في gemini_fallbacks قبل ما نستسلم."""


# مهلة نداء Gemini الواحد: 120 ثانية كانت دقيقتين من لا شيء لما النداء يعلّق.
# عدد المحاولات والمهل بينها زي ما هي - اللي بيتغير بس السقف الزمني للنداء.
GEMINI_TIMEOUT = 45


def gemini(prompt, cfg=None, http=requests, sleep_fn=None, role=None):
    """نداء النص من طبقة المزوّدين: Gemini الأول، وOpenRouter بديل لو الكوتة خلصت.

    نفس التوقيع ونفس الرد ونفس الأخطاء زي gemini_only، فكل اللي بينادي
    writer.gemini بياخد الدوران على OpenRouter من غير أي تغيير عنده. ومفتاح
    OpenRouter مش موجود = Gemini لوحده زي الأول بالظبط. role بيحدد موديل
    OpenRouter اللي يرد، واللوج بيسجّل الدور.
    """
    return providers.text(prompt, cfg=cfg, http=http, sleep_fn=sleep_fn, role=role)


def gemini_only(prompt, cfg=None, http=requests, sleep_fn=None):
    """نداء Gemini اللي بيرجع JSON. بيرمي QuotaStop / PermanentError / GeminiTransientError.

    خطأ مؤقت (5xx أو 408/425 أو قطع اتصال أو رد مش على الشكل) بيتعاد بعد مهلة
    قصيرة. 400/401/403 ومفتاح غلط بيفشلوا على طول من غير أي إعادة. لو موديل
    خلص محاولاته بننتقل للموديل اللي بعده في gemini_fallbacks. و429 كمان
    بيدوّر على الموديل اللي بعده (محاولة واحدة لكل موديل) بدل ما يوقف التشغيل:
    ممكن الكوتة تكون خلصت على موديل واحد بس. لو كل الموديلات ردت 429 بنرمي
    QuotaStop، واللي فوق بيقرر يكمل بالسكربت اللي معاه.
    """
    cfg = config.CFG if cfg is None else cfg
    sleep_fn = sleep_fn or time.sleep
    key = cfg.get("gemini_key")
    if not key or key == PLACEHOLDER_KEY:
        raise PermanentError("مفتاح Gemini غير موجود أو لم يتم تحديثه في config.json")

    models = [cfg.get("gemini_model", "gemini-3.6-flash")]
    for m in (cfg.get("gemini_fallbacks") or []):
        if isinstance(m, str) and m and m not in models:
            models.append(m)

    attempts = len(RETRY_DELAYS) + 1
    last_error = None
    missing = []
    quota = []
    for model in models:
        url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
               % model)
        headers = {"x-goog-api-key": key}
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
        for attempt in range(attempts):
            try:
                r = http.post(url, headers=headers, json=body, timeout=GEMINI_TIMEOUT)
                status = r.status_code
                if status == 429:
                    raise _ModelQuota("Gemini HTTP 429 for model %s" % model)
                if status == 404:
                    raise _ModelMissing("Gemini HTTP 404 for model %s" % model)
                if 400 <= status < 500 and status not in (408, 425):
                    raise PermanentError("Gemini HTTP %s: %s" % (status, str(r.text)[:150]))
                if status >= 500 or status in (408, 425):
                    raise GeminiTransientError("Gemini HTTP %s" % status)
                if hasattr(r, "raise_for_status"):
                    r.raise_for_status()
                payload = r.json()
                cands = (payload or {}).get("candidates") or []
                if not cands:
                    raise GeminiTransientError("Gemini returned no candidates")
                parts = ((cands[0] or {}).get("content") or {}).get("parts") or []
                if not parts or not isinstance(parts[0], dict) or "text" not in parts[0]:
                    raise GeminiTransientError("Gemini returned no text part")
                txt = parts[0]["text"]
                txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
                result = json.loads(txt)
                if not isinstance(result, (dict, list)):
                    raise ValueError("Gemini returned unexpected JSON")
                _note_model(model)
                if quota or missing:
                    print("Gemini answered from model %s (after %s)"
                          % (model, ", ".join(quota + missing)), flush=True)
                return result
            except (QuotaStop, PermanentError):
                raise
            except _ModelMissing as e:
                last_error = e
                missing.append(model)
                print("Gemini model %s not available (HTTP 404), trying the next model"
                      % model, flush=True)
                break
            except _ModelQuota as e:
                last_error = e
                quota.append(model)
                i = models.index(model)
                nxt = models[i + 1] if i + 1 < len(models) else None
                print("Gemini model %s out of quota (HTTP 429)%s"
                      % (model, ", rotating to %s" % nxt if nxt else ", no model left"),
                      flush=True)
                break
            except Exception as e:
                last_error = e
                if attempt + 1 < attempts:
                    delay = RETRY_DELAYS[attempt]
                    print("Gemini retry %d/%d (model=%s, %s) in %ds"
                          % (attempt + 1, len(RETRY_DELAYS), model, repr(e)[:120], delay),
                          flush=True)
                    sleep_fn(delay)
                else:
                    _STATE["fails"] += 1
                    nxt = models[models.index(model) + 1] if model in models and \
                        models.index(model) + 1 < len(models) else None
                    print("Gemini model %s failed all %d attempts (%s)%s"
                          % (model, attempts, repr(e)[:120],
                             ", rotating to %s" % nxt if nxt else ", no model left"),
                          flush=True)

    names = ", ".join(models)
    if quota and len(quota) + len(missing) == len(models):
        errors.note_quota()
        raise QuotaStop("Gemini quota exhausted (429) on %s" % ", ".join(quota))
    if missing and len(missing) == len(models):
        raise PermanentError("كل موديلات Gemini غير موجودة (%s): %s"
                             % (names, str(last_error)[:150]))
    raise GeminiTransientError("فشل Gemini بعد كل المحاولات (%s): %s"
                               % (names, str(last_error)[:150]))


def words_for(minutes, scenes_count, default, cfg=None):
    """كلمات المشهد الواحد من المدة المطلوبة.

    المدة بتتحوّل لكلمات بموديل النص (حروف ونقط وفواصل)، أو بـvoice_wpm لو
    حد ثبّتها في الإعدادات. الرقم ده مجرد بداية: مرحلة الطول بعد الصوت هي
    اللي بتحكم في الآخر.
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return default
    if m <= 0 or scenes_count <= 0:
        return default
    total = pace.secs_to_words(m * 60.0, cfg)
    if total <= 0:
        return default
    return max(12, min(160, int(round(float(total) / int(scenes_count)))))


HARAKAT = set("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670")


def tashkeel_ratio(text):
    """نسبة الحروف اللي عليها حركة: مقياس سريع للتشكيل الكامل."""
    letters = [c for c in str(text or "") if "\u0621" <= c <= "\u064a"]
    if not letters:
        return 0.0
    marks = sum(1 for c in str(text or "") if c in HARAKAT)
    return marks / float(len(letters))


def script_prompt(head, topic_line, scenes_count, words, fmt, extra=""):
    schema = ('أعد JSON بهذا الشكل فقط:\n'
              '{"topic": "الاسم بالعربية (English name)", "title": "...", "thumb_text": "...", '
              '"description": "...", "tags": ["..."], "hashtags": ["#هاشتاج"],\n'
              '"scenes": [{"chapter": "...", "narration": "...", "search_query": "2-4 English words naming the '
              'concrete main subject of THIS scene and always including its specific name, e.g. Great Pyramid Giza; '
              'never generic words alone. Choose the most visually identifiable subject explicitly '
              'described in THIS scene narration; use its exact proper name when available. '
              'Avoid broad categories such as nature, history, science, or landscape. '
              'Never a person, a people word, or the name of a prophet, companion, caliph '
              'or angel. '
              'Do not add subjects, locations, or details absent from the narration. '
              'Keep the query focused on one main visual subject", '
              '"image_prompt": "English, 6-14 words: one concrete subject in one setting, '
              'literally depicting the exact visual content of THIS scene narration with the same '
              'specific place, objects, and animals. One short phrase, no sentences, no lists. '
              'NO PEOPLE AT ALL: no men, women, children, faces or crowds, and never a prophet, '
              'companion, caliph or angel. If the scene is about a person, describe the place and '
              'objects around them instead (a wide shot of the setting). '
              'Do not invent or substitute subjects"}]}')
    return (head + "\n" + topic_line + "\n"
            "اكتب السيناريو بالعربية الفصحى المعاصرة في " + str(scenes_count) +
            " مشهدا، كل مشهد حوالي " + str(words) + " كلمة للتعليق الصوتي.\n"
            "ممنوع أي كلمة عامية أو لهجة محلية (مصرية أو خليجية أو شامية)، وممنوع "
            "الشرح بلغة أجنبية إلا لأسماء الأعلام والمواضع.\n"
            "شكل الفيديو: " + fmt + "\n"
            "اكتب جملا واضحة وقصيرة (حتى ١٥ كلمة) بعلامات ترقيم سليمة، بدون أقواس أو رموز، "
            "ليسهل نطقها بصوت آلي.\n"
            "وانتبه لحروف الجر وصيغة الفعل: «يُذْهِلُ ... بِهَذَا» مش «لِهَذَا»، "
            "و«أَعْجَبَك» مش «عَجَبَك». راجع الحرف والصيغة قبل ما تكتب.\n"
            "كل مشهد لازم يذكر مكانا أو شيئا ملموسا (بيت، سوق، بئر، جبل، صحراء، حيوان، "
            "أداة، ثوب، ضوء) عشان الصورة يكون لها حاجة محددة ترسمها، خصوصا المشاهد اللي "
            "بطلها شخص.\n"
            "التعليق حكاية مش وصف صورة: ممنوع توصف الشكل أو الإطار أو الزخرفة أو العناصر "
            "المرسومة — احكِ الحدث والمعنى. وصف الصورة مكانه في image_prompt الإنجليزي بس.\n"
            "اكتب نص التعليق مشكولاً تشكيلاً كاملاً: كل حرف بحركته (فتحة/ضمة/كسرة/سكون/"
            "تنوين/شدة)، لأن الصوت الآلي بيخمّن الحركات لما تغيب والنطق بيطلع غلط.\n"
            "التعليق سرد فقط: ممنوع أي كلام عن المصادر أو عن صحة المعلومة أو أي جدال "
            "مع النفس زي «فهل نعتبر هذه القصة مما يروى أم نتحفظ على تفاصيلها»، وممنوع "
            "مخاطبة المشاهد بما يجب أن يعتقده. لو تفصيلة مشكوك فيها اسكت عنها ولا تناقشها. "
            "سؤال البداية وسؤال النهاية مطلوبين زي ما هما، واحد فقط في كل واحد منهم.\n"
            "ابدأ أول مشهد بسؤال صادم أو معلومة غريبة، وانهِ بسؤال للمشاهد، واختم آخر مشهد بجملة: "
            + cta_guard.CTA_LINE + "\n" +
            title_rules.RULES + "\n"
            "الوصف: أول جملة افتتاحية قوية تشد المشاهد (أول 125 حرفا هي اللي بتظهر)، "
            "بعدها 2 إلى 3 جمل تلخص الفيديو بمعلومات صحيحة، وفي الآخر سؤال يحفز التعليقات. "
            "ابدأ الوصف بالكلمة المفتاحية الرئيسية للموضوع في أول 60 حرفا. "
            "لا تكتب روابط ولا أسماء منصات داخل الوصف لأنها بتتضاف تلقائيا. "
            "الهاشتاجات 5: ثلاثة منتشرة في نفس المجال واثنان خاصان بالموضوع، بدون تكرار. "
            "اجعل الكلمات المفتاحية (tags) دقيقة جداً ومبنية على أكثر ما يبحث عنه الناس في هذا الموضوع (SEO)، وليس مجرد كلمات عامة.\n"
            + (extra + "\n" if extra else "") + schema)


def is_valid_script(d):
    return bool(isinstance(d, dict) and isinstance(d.get("scenes"), list) and d["scenes"]
                and d.get("topic") and d.get("title"))


def generate(head, topic_line, scenes_count, words, fmt, gemini_fn=None, on_repeat=None,
             cfg=None):
    """يطلب سيناريو، ويرفض موضوعا مكررا، ويعيد المحاولة 4 مرات."""
    gemini_fn = gemini_fn or for_role("script", cfg)
    extra = religious.prompt_block(cfg)

    def _finish(d):
        # قبل الرندر: سطر الاشتراك وأي كلمة غلط معروفة بتتصحح هنا
        cta_guard.fix_script(d)
        for word, scene_no in cta_guard.scan(d):
            hint = cta_guard.hint_for(word)
            print("CTA GUARD: «%s» في المشهد %d محتاجة مراجعة (مش اتغيرت)%s"
                  % (word, scene_no,
                     (" — الاقتراح: «%s»" % hint) if hint else ""), flush=True)
        return d

    best = None
    for attempt in range(4):
        d = gemini_fn(script_prompt(head, topic_line, scenes_count, words, fmt, extra))
        if not is_valid_script(d):
            print("Script response malformed - retrying")
            continue
        issues = title_rules.problems(d.get("title"))
        if issues:
            # العنوان الناقص مش سبب لوقف النشر: بنطلب غيره، ولو كرّر بنكمّل
            # بالأطول ونسجل تحذير واضح في اللوج.
            print("TITLE RULE: «%s» — %s" % (d.get("title"), title_rules.describe(issues)),
                  flush=True)
            if best is None or title_rules.length(d.get("title")) > title_rules.length(
                    best.get("title")):
                best = d
            continue
        if on_repeat is None or not on_repeat(d["topic"]):
            return _finish(d)
        print("Topic already used (%s) - asking for another" % d["topic"])
    if best is not None:
        print("TITLE RULE: مفيش عنوان مطابق بعد 4 محاولات - بنكمّل بالأطول", flush=True)
        return _finish(best)
    raise PermanentError("Gemini مرجّعش موضوع جديد بعد 4 محاولات")


def count_words(data):
    """عدد كلمات التعليق في السكربت كله."""
    return sum(len(str(s.get("narration") or "").split())
               for s in (data or {}).get("scenes") or [])


def _digits(text):
    return set(re.findall(r"[0-9٠-٩]+", str(text or "")))


def expand_script(data, target, scenes_count, gemini_fn=None, cfg=None, log=print):
    """يعمّق المشاهد اللي أقل من نصيبها من الكلمات، من غير أي معلومة جديدة.

    كل محاولة بتسجّل نتيجتها: كام مشهد اتعرض، وكام اتقبل، وكام اترفض وليه،
    أو خطأ النداء. محاولة ما غيّرتش حاجة بتتعاد مرة واحدة قبل ما تتحسب.
    """
    gemini_fn = gemini_fn or for_role("style", cfg)
    scenes = (data or {}).get("scenes") or []
    if not scenes or target <= 0:
        return False
    per = max(1, int(round(float(target) / max(1, int(scenes_count or len(scenes))))))
    short = [(i, str(s.get("narration") or ""))
             for i, s in enumerate(scenes)
             if len(str(s.get("narration") or "").split()) < per * 0.9]
    if not short:
        log("Script expansion: every scene is already at %d words, nothing to deepen" % per)
        return False
    growth = _max_growth(cfg)
    items = [{"i": i, "words": per, "narration": text} for i, text in short]
    rules = religious.prompt_block(cfg)
    prompt = (
        (rules + "\n\n" if rules else "") +
        "أنت كاتب سيناريو عربي. عندك مشاهد أقل من الطول المطلوب، والمطلوب تعميق "
        "اللي فيها بالفعل: تفاصيل وصفية من نفس المحتوى، جملة أوضح، صورة بلاغية من "
        "نفس النص. ممنوع تماما إضافة أي معلومة جديدة: ممنوع أسماء جديدة، أو أرقام "
        "جديدة، أو تواريخ، أو أحاديث، أو آيات، أو ادعاءات، أو فتوى. نفس الترتيب "
        "ونفس المعنى، وبنفس الأسلوب الفصيح. ممنوع إضافة أسئلة للمشاهد أو كلام عن "
        "المصادر أو التحقق أو جدال مع النفس. "
        'أعد JSON فقط بهذا الشكل: {"scenes": [{"i": 0, "narration": "..."}]}\n\n'
        + json.dumps({"scenes": items}, ensure_ascii=False))
    log("Script expansion: %d scene(s) offered, ~%d words each" % (len(short), per))
    # محاولة واحدة بس: أي باس بيرجع من غير تغيير بيوقف التوسيع. إعادة تانية
    # كانت نداء موديل كامل تاني بنفس النتيجة تقريبًا، والوقت هو اللي بيدفع.
    for try_no in (1, 2):
        try:
            res = gemini_fn(prompt)
        except QuotaStop:
            # الكوتة خلصت: مفيش إعادة ومفيش محاولة تانية، بنكمل بالسكربت اللي معانا.
            _STATE["quota"] = _STATE.get("quota", 0) + 1
            log("QUOTA: expansion skipped, continuing with %d words (target %d)"
                % (count_words(data), target))
            return False
        except PermanentError:
            raise
        except Exception as e:
            log("Script expansion attempt %d: model call failed: %r" % (try_no, e))
            continue
        got = (res.get("scenes") or []) if isinstance(res, dict) else []
        log("Script expansion attempt %d (model=%s): model returned %d scene(s)"
            % (try_no, last_model() or "unknown", len(got)))
        applied, rejected, unchanged = 0, [], 0
        for item in got:
            if not isinstance(item, dict):
                rejected.append("item is not an object")
                continue
            try:
                i = int(item.get("i"))
            except (TypeError, ValueError):
                rejected.append("missing scene index")
                continue
            if i >= len(scenes):
                rejected.append("scene %d is out of range" % (i + 1))
                continue
            old = str(scenes[i].get("narration") or "")
            new = str(item.get("narration") or "").strip()
            if not new:
                rejected.append("scene %d: empty text" % (i + 1))
                continue
            if new == old:
                unchanged += 1
                continue
            if len(new.split()) <= len(old.split()):
                rejected.append("scene %d: not longer (%d -> %d words)"
                                % (i + 1, len(old.split()), len(new.split())))
                continue
            limit = _growth_limit(len(old.split()), per, growth)
            if len(new.split()) > limit:
                rejected.append("scene %d: grew %d -> %d words (limit %d)"
                                % (i + 1, len(old.split()), len(new.split()), limit))
                continue
            recall = word_recall(old, new)
            if recall < 0.6:
                rejected.append("scene %d: word_recall %.2f" % (i + 1, recall))
                continue
            extra = _digits(new) - _digits(old)
            if extra:
                rejected.append("scene %d: new numbers %s"
                                % (i + 1, ",".join(sorted(extra))[:20]))
                continue
            scenes[i]["narration"] = new
            applied += 1
        if applied == 0 and got and unchanged == len(got):
            # رد بنفس النص = النداء فشل، مش إن المحتوى مرفوض
            _STATE["fails"] += 1
            log("Script expansion attempt %d: expansion returned the input unchanged "
                "(model=%s): treating as provider failure - stopping"
                % (try_no, last_model() or "unknown"))
            break
        log("Script expansion attempt %d (model=%s): applied %d, rejected %d%s"
            % (try_no, last_model() or "unknown", applied, len(rejected),
               (" (" + "; ".join(rejected[:4]) + ")") if rejected else ""))
        if applied:
            return True
        log("Script expansion attempt %d changed nothing - stopping "
            "(a second pass is a full model call for the same result)" % try_no)
        break
    log("Script expansion: gave up after %d tries, no scene changed" % try_no)
    return False


def enforce_length(data, minutes, scenes_count, words, gemini_fn=None, cfg=None, log=print):
    """يتأكد إن السكربت طويل بما يكفي للمدة المطلوبة، قبل التدقيق.

    الطول المطلوب بيتحسب من المدة × سرعة الصوت الفعلية (voice_wpm)، وبيتقارن
    بخطة المشاهد (عدد المشاهد × كلمات المشهد). لو الاتنين مختلفين، اللوج بيقول
    كده بدل ما نختار واحد بصمت. ولو السكربت طلع أقل من النسبة المطلوبة،
    بنطلب تعميق المشاهد القصيرة (مش إضافة معلومات) بعدد محاولات محدود.
    """
    cfg = config.CFG if cfg is None else cfg
    reset_stats()
    try:
        want_secs = float(minutes or 0) * 60.0
    except (TypeError, ValueError):
        want_secs = 0.0
    for_duration = pace.secs_to_words(want_secs, cfg) if want_secs > 0 else 0
    if for_duration <= 0:
        return data
    # هامش للتدقيق: الكاتب لو وصل الهدف بالظبط، التدقيق بيشيل حتة منه والفيديو
    # بيطلع قصير. فبنكتب زيادة بنسبة الشrink المتوقعة.
    try:
        head = float(cfg.get("fact_check_expected_shrink", DEFAULT_SHRINK_HEADROOM))
    except (TypeError, ValueError):
        head = DEFAULT_SHRINK_HEADROOM
    head = min(max(head, 0.0), 0.8)
    target = int(round(for_duration / (1.0 - head))) if head else for_duration
    try:
        share = float(cfg.get("script_min_fill", 0.90))
    except (TypeError, ValueError):
        share = 0.90
    try:
        attempts = int(cfg.get("script_expand_attempts", 2))
    except (TypeError, ValueError):
        attempts = 2
    plan = int(scenes_count or 0) * int(words or 0)
    if plan and abs(plan - target) > target * 0.15:
        log("SCRIPT LENGTH: plan %d words (%d scenes x %d) vs %d from the duration - "
            "the duration wins" % (plan, int(scenes_count or 0), int(words or 0), target))
    if target != for_duration:
        log("SCRIPT LENGTH: target %d (%d for the duration + %.0f%% fact-check headroom)"
            % (target, for_duration, head * 100))
    got = count_words(data)
    first = got
    n_scenes = len((data or {}).get("scenes") or [])
    if n_scenes:
        log("SCRIPT LENGTH: asked ~%d words per scene (%d scenes), got %d words (%.1f/scene)"
            % (max(1, target // n_scenes), n_scenes, got, got / float(n_scenes)))
    log("SCRIPT LENGTH: %d words, target %d (attempt 0)" % (got, target))
    for attempt in range(1, max(0, attempts) + 1):
        if got >= target * share:
            break
        if not expand_script(data, target, scenes_count, gemini_fn, cfg, log):
            log("SCRIPT LENGTH: attempt %d produced no change" % attempt)
            if _STATE.get("quota"):
                break            # الكوتة خلصت: مفيش محاولة تانية ولا إعادة
            continue
        got = count_words(data)
        log("SCRIPT LENGTH: %d words, target %d (attempt %d)" % (got, target, attempt))
    st = call_stats()
    log("SCRIPT YIELD: %d words written, %d after expansion, models %s, %d failed call(s)"
        % (first, got, ",".join(st["models"]) or "unknown", st["fails"]))
    if _STATE.get("quota"):
        # الكوتة خلصت في التوسيع: بنكمل بالسكربت الحالي، إلا لو قصير لدرجة إن
        # الفيديو يطلع ناقص بشكل واضح - ساعتها بنوقف برسالة صريحة.
        try:
            floor = float(cfg.get("fact_check_min_fill", DEFAULT_QUOTA_FILL))
        except (TypeError, ValueError):
            floor = DEFAULT_QUOTA_FILL
        need = int(round(for_duration * floor))
        if got < need:
            # قرار صاحب المشروع: السكربت القصير بيكمّل، وأرضية المدة في VERIFY
            # هي اللي بتحكم في الآخر. وقف البناء هنا كان بيسيب المعاد من غير فيديو.
            log("SCRIPT LENGTH: short and the quota is gone (%d of %d words, %.0f%%) - "
                "continuing; the duration floor decides the final call"
                % (got, need, got * 100.0 / max(1, need)))
        log("QUOTA: continuing with the short script - %d words fill %.0f%% of the "
            "%d words the duration needs (floor %.0f%%)"
            % (got, got * 100.0 / max(1, for_duration), for_duration, floor * 100))
    if got < target * share:
        log("SCRIPT LENGTH: still short (%d of %d, %.0f%%) - the min-fill gate decides"
            % (got, target, got * 100.0 / max(1, target)))
    return data


def expand_scenes(scenes, targets, gemini_fn=None, cfg=None):
    """تطويل مشاهد قصيرة مرة واحدة: نفس المعلومات بكلمات أكتر.

    scenes: النصوص الحالية، targets: {index: عدد الكلمات المطلوب}.
    بيرجع {index: النص الجديد} للمشاهد اللي اتقبلت بس. بيرفض أي مشهد اتغيّر
    معناه (كلمات الأصل لازم تفضل موجودة) أو ما طالش بفارق واضح.
    """
    gemini_fn = gemini_fn or for_role("style", cfg)
    if not targets:
        return {}
    items = [{"i": int(i), "words": int(targets[i]),
              "narration": str(scenes[i] or "")} for i in sorted(targets)]
    rules = religious.prompt_block(cfg)
    prompt = (
        (rules + "\n\n" if rules else "") +
        "أنت كاتب سيناريو عربي. عندك مشاهد فيديو قصيرة عن نفس الموضوع، والمطلوب "
        "تطويل كل مشهد لعدد الكلمات المطلوب بنفس المعلومات بالظبط: زوّد تفاصيل "
        "وصفية وسياق من نفس الموضوع، وما تحذفش أي معلومة موجودة، وما تضيفش رقم "
        "أو اسم أو ادعاء جديد غير موجود أصلاً. نفس الأسلوب الفصيح، جمل قصيرة. "
        'أعد JSON فقط بهذا الشكل: {"scenes": [{"i": 0, "narration": "..."}]}\n\n'
        + json.dumps({"scenes": items}, ensure_ascii=False))
    try:
        res = gemini_fn(prompt)
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        print("Expand skipped:", repr(e)[:100])
        return {}
    out = {}
    for item in (res.get("scenes") or []) if isinstance(res, dict) else []:
        if not isinstance(item, dict):
            continue
        try:
            i = int(item.get("i"))
        except (TypeError, ValueError):
            continue
        if i not in targets or i >= len(scenes):
            continue
        old = str(scenes[i] or "")
        t = str(item.get("narration") or "").strip()
        if not t or len(t) < len(old) * 1.15:
            continue
        limit = _growth_limit(len(old.split()), targets.get(i, 0), _max_growth(cfg or {}))
        if len(t.split()) > limit:
            print("Expand rejected scene %d: grew %d -> %d words (limit %d)"
                  % (i + 1, len(old.split()), len(t.split()), limit))
            continue
        if word_recall(old, t) < 0.5:
            print("Expand rejected scene %d: meaning changed" % (i + 1))
            continue
        out[i] = t
    return out


def proofread(data, gemini_fn=None, cfg=None):
    """تدقيق لغوي: إملاء ونحو وترقيم، من غير تغيير المعنى.

    بيرفض أي مشهد اتغير أكتر من اللازم، وبيسيب النص الأصلي لو الرد مش على الشكل.
    """
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("proofread", True):
        return data
    gemini_fn = gemini_fn or for_role("style", cfg)
    try:
        orig = [x["narration"] for x in data["scenes"]]
        inp = json.dumps({"title": data["title"], "description": data.get("description", ""),
                          "thumb_text": data.get("thumb_text", ""),
                          "scenes": [{"narration": t} for t in orig]}, ensure_ascii=False)
        res = gemini_fn(
            "أنت مدقق لغوي عربي محترف. صحّح الأخطاء الإملائية والنحوية والمطبعية وعلامات الترقيم "
            "في النص التالي (الهمزات، التاء المربوطة والهاء، الألف المقصورة، الضاد والظاء، "
            "الكلمات المكررة، ركاكة التركيب)، واستبدل الكلمات العامية والأجنبية الدخيلة بمقابلها "
            "الفصيح المبسط، دون تغيير المعنى ودون حذف أو إضافة أي معلومة، وبنفس عدد المشاهد "
            "وطول كل مشهد تقريبا. لا تغيّر السؤال في أول مشهد ولا الجملة الختامية في آخر مشهد. "
            'أعد JSON فقط بهذا الشكل: {"title": "...", "description": "...", "thumb_text": "...", '
            '"scenes": [{"narration": "..."}]}\n\n' + inp)
        sc = res.get("scenes", []) if isinstance(res, dict) else []
        if len(sc) != len(orig):
            print("Proofread skipped: bad response shape")
            return data
        ok = 0
        for old, new in zip(data["scenes"], sc):
            t = (new.get("narration") or "").strip() if isinstance(new, dict) else ""
            if t and 0.75 <= len(t) / max(1, len(old["narration"])) <= 1.3 \
                    and word_recall(old["narration"], t) >= 0.6:
                old["narration"] = t
                ok += 1
        for k in ("title", "description", "thumb_text"):
            v = res.get(k)
            if isinstance(v, str) and v.strip():
                data[k] = v.strip()
        print("Proofread: %d/%d scenes" % (ok, len(orig)))
    except QuotaStop:
        # الكوتة خلصت: بنكمل بالنص زي ما هو، والتدقيق اللغوي مش بوابة نشر.
        print("QUOTA: proofread skipped, continuing with the text as written", flush=True)
    except PermanentError:
        raise
    except Exception as e:
        print("Proofread skipped:", repr(e)[:80])
    return data
