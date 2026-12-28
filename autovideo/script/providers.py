"""مزوّدو النص: Gemini الأول، وOpenRouter بديل لما كوتة Gemini تخلص.

المزوّد مواصلة مش سلوك: نفس البرومبت، ونفس الرد المطلوب (JSON)، ونفس الرفض لو
الرد مش على الشكل. اللي بيتغيّر هو مين بيرد، واللوج بيقول مين وبأنهي موديل.

مفيش مفتاح OpenRouter = السلوك القديم بالظبط: Gemini لوحده، ومفيش أي نداء
لـOpenRouter ومفيش أي خطأ زيادة.
"""
import json
import os
import re
import threading
import time

import requests

from autovideo import config, errors
from autovideo.errors import GeminiTransientError, PermanentError, QuotaStop

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# الأدوار: كل دور ليه موديله المجاني على OpenRouter، والاسم في الإعدادات
# (script_model و review_model و style_model) بيغيّره من غير أي كود.
#   script: Gemma 4 31B Instruct — كتابة عربية طويلة + JSON صارم، 140+ لغة، 256K.
#   review: Nemotron 3 Ultra 550B — أكبر موديل استنتاج في القائمة المجانية،
#           وعيلة تانية خالص، فالمراجعة رأي تاني فعلاً مش نفس الموديل.
#   style:  Nemotron 3.5 Lightning — أسرع وأرخص في الطلبات، والمرحلة دي أكتر
#           مرحلة بتنادي (مشهد مشهد) وأقلها تفكيرًا.
# فحص حي بمفتاح البايبلاين (24 ديسمبر 2026، بروبت عربي قصير لكل موديل):
#   gemma-4-31b-it     429 (0.1s)      gemma-4-26b-a4b-it 429 (0.1s)
#   glm-5.3            429 Retry-After 5s
#   intellect-4        429 Retry-After 1s
#   nemotron-3-ultra   404 (مش موجود في الخطة المجانية)
#   nemotron-3.5-super-vl   رد 200 في 0.9s
#   nemotron-3.5-lightning  رد 200 في 1.0s
# يعني: عيلة gemma وglm وintellect واقعة دلوقتي، واللي بيرد فعلاً هو النيموترون.
# فالسلسلة بتبدأ باللي بيرد، والباقي بيتحط ورا كاحتياطي لو رجع تاني.
ROLE_DEFAULTS = {
    "script": "google/gemma-4-31b-it:free",
    # المراجعة على nemotron-3.5-lightning: أسرع موديل بيرد فعلاً (رد في 1.0s)،
    # والمراجعة محتاجة رد سريع أكتر من موديل ضخم بطيء.
    "review": "nvidia/nemotron-3.5-lightning:free",
    # التنقيح على نفس الموديل: المرحلة دي أكتر مرحلة بتنادي (مشهد مشهد).
    "style": "nvidia/nemotron-3.5-lightning:free",
}

# سلسلة كل دور، بالترتيب: لو موديل الدور زحم أو اتشال، اللي بعده على طول.
# ملاحظة على script: الكاتب على Gemini أصلاً، وسلسلة OpenRouter دي بتشتغل بس لو
# كوتة Gemini خلصت. موديلها الأول gemma-4-31b-it سايبه زي ما هو لأن المراجع لازم
# يفضل عيلة تانية غير الكاتب (وده مثبت في الاختبارات)، وهو بيقع في 0.1s فالدوران
# بيوصل للنيموترون على طول.
ROLE_FALLBACKS = {
    # مفيش موديل VL في مسار النص: موديل رؤية مش بيكتب نثر عربي، وقعدته على
    # الطلب كانت بتقتل الدور كله. الأسرع الأول، والبدائل نصية.
    "script": ("nvidia/nemotron-3.5-lightning:free",
               "google/gemma-4-26b-a4b-it:free",
               "z-ai/glm-5.3:free"),
    "review": ("z-ai/glm-5.3:free",
               "prime-intellect/intellect-4:free"),
    "style": ("google/gemma-4-26b-a4b-it:free",
              "prime-intellect/intellect-4:free"),
}

# مين يبدأ لكل دور: الكتابة Gemini الأول (جودة النثر العربي هي صوت القناة)،
# والمراجعة والتنقيح OpenRouter الأول (عيلة تانية فعلاً، وبتخفّف الحمل عن
# Gemini في أيام الـ503). الاسم في الإعدادات: <role>_provider.
ROLE_PROVIDERS = {
    "script": "gemini",
    "review": "openrouter",
    "style": "openrouter",
}

# الموديل الافتراضي لما مفيش دور (أو دور مش معروف): موديل الكتابة.
DEFAULT_OPENROUTER_MODEL = ROLE_DEFAULTS["script"]
# بديل احتياطي لأي دور مالوش سلسلة مكتوبة فوق.
DEFAULT_OPENROUTER_FALLBACKS = ("z-ai/glm-5.3:free",)

# ميزانية نداء OpenRouter بالدور: الموديلات المجانية بتقعد دقايق على الطلب،
# والمهمة كلها بتستنى. السقف هنا بيقتل النداء المعلّق، مش النداء الكبير.
#   review 90: البرومبت هو السكربت كله، والرد verdicts لكل مشهد - 25 ثانية
#              كانت بتقتله وهو شغال (تشغيل 68: اتساب بعد 25.0s ورجع لـGemini).
#   style  30: مشهد مشهد، والرد قصير.
#   script 60: بيشتغل بس لو كوتة Gemini خلصت، والرد سكربت كامل.
OPENROUTER_BUDGETS = {
    "review": 90.0,
    "style": 30.0,
    "script": 60.0,
}
# الافتراضي لأي دور مش مذكور فوق (أو دور فاضي).
OPENROUTER_BUDGET = 25.0


def openrouter_budget(role):
    """ميزانية النداء الواحد للدور ده بالثواني."""
    return float(OPENROUTER_BUDGETS.get(str(role or "").strip(), OPENROUTER_BUDGET))


class OpenRouterTimeout(Exception):
    """نداء OpenRouter عدّى الميزانية: فشل الدور، مش عيب في المحتوى."""
# نفس مهل Gemini: ٣ ثم ٨ ثم ٢٠ ثانية، يعني ٤ محاولات للموديل الواحد
RETRY_DELAYS = (3, 8, 20)


class OpenRouterTransientError(Exception):
    """خطأ مؤقت من OpenRouter (5xx أو قطع اتصال أو رد مش على الشكل). يُعاد المحاولة."""


class _ModelQuota(Exception):
    """الموديل ده خلصت كوتته (429): نجرب اللي بعده عند نفس المزوّد."""


class _ModelMissing(Exception):
    """الموديل مش موجود (404): نجرب اللي بعده."""


def openrouter_key(cfg=None):
    """مفتاح OpenRouter من الإعدادات أو من البيئة. فاضي = OpenRouter مقفول.

    بيقبل الاسمين openrouter_key و openrouter_api_key عشان تغيير الاسم بعدين
    ما يكسرش حاجة.
    """
    cfg = config.CFG if cfg is None else cfg
    key = ((cfg or {}).get("openrouter_key")
           or (cfg or {}).get("openrouter_api_key")
           or os.environ.get("OPENROUTER_API_KEY")
           or "")
    return str(key).strip()


def openrouter_models(cfg=None, role=None):
    """سلسلة موديلات OpenRouter للدور ده: موديله ثم البدائل، بدون تكرار.

    الترتيب: <role>_model، وبعده openrouter_model (تجاوز عام لكل الأدوار)،
    وبعده الافتراضي المخصص للدور. البدائل من openrouter_fallbacks.
    """
    cfg = config.CFG if cfg is None else cfg
    role = str(role or "").strip()
    first = None
    if role:
        first = (cfg or {}).get(role + "_model")
    first = (first or (cfg or {}).get("openrouter_model")
             or ROLE_DEFAULTS.get(role) or DEFAULT_OPENROUTER_MODEL)
    models = [str(first)]
    extra = (cfg or {}).get(role + "_fallbacks") if role else None
    if extra is None:
        extra = (cfg or {}).get("openrouter_fallbacks")
    if extra is None:
        extra = ROLE_FALLBACKS.get(role, DEFAULT_OPENROUTER_FALLBACKS)
    for m in extra or []:
        if isinstance(m, str) and m and m not in models:
            models.append(m)
    return models


def role_provider(role, cfg=None):
    """مين يبدأ للدور ده: "openrouter" أو "gemini"."""
    cfg = config.CFG if cfg is None else cfg
    role = str(role or "").strip()
    if not role:
        return "gemini"
    value = str((cfg or {}).get(role + "_provider")
                or ROLE_PROVIDERS.get(role) or "gemini").strip().lower()
    return "openrouter" if value.startswith("openrouter") else "gemini"


# أدوار اتأكد في التشغيل ده إن OpenRouter مش هيرد فيها (كوتة أو مفتاح غلط):
# بنروح على Gemini على طول بدل ما نحرق طلب فاشل مع كل نداء.
_DOWN = set()

# مفتاح Gemini اترفض في التشغيل ده (401/403): نفس الفكرة بالعكس. المفتاح
# الباطل مش هيرجع سليم في نص التشغيل، فكل نداء بعده بيروح على OpenRouter على
# طول بدل ما يحرق محاولة فاشلة في كل مرحلة. الرفض اللي مش مصادقة (محتوى
# مرفوض، بيانات تالفة) بيفضل PermanentError زي ما هو.
_GEMINI_DOWN = {"seen": False, "why": ""}

# Gemini رد 5xx (503/502/500) في التشغيل ده: المفتاح سليم بس المزوّد نفسه واقع.
# من غير العلامة دي، كل نداء بيحرق ٤ محاولات ومهل ٣+٨+٢٠ ثانية، وفي الآخر
# التشغيل بيموت بـGeminiTransientError وفيه مزوّد تاني شغال (OpenRouter).
_GEMINI_FLAKY = {"seen": False, "why": ""}

# علامات رفض المفتاح في رسالة الخطأ: Gemini بيرجّع HTTP 400/401/403 مع
# API_KEY_INVALID أو UNAUTHENTICATED، والرسالة العربية لما المفتاح مش موجود.
AUTH_MARKERS = ("HTTP 401", "HTTP 403", "UNAUTHENTICATED", "PERMISSION_DENIED",
                "API_KEY_INVALID", "API key not valid",
                "مفتاح Gemini غير موجود")


def gemini_down():
    """هل مفتاح Gemini اترفض في التشغيل ده؟"""
    return bool(_GEMINI_DOWN["seen"])


def gemini_flaky():
    """هل Gemini رجّع خطأ سيرفر (5xx) في التشغيل ده؟"""
    return bool(_GEMINI_FLAKY["seen"])


def _mark_gemini_flaky(why=""):
    _GEMINI_FLAKY["seen"] = True
    _GEMINI_FLAKY["why"] = str(why or "")[:160]


def _is_auth_error(exc):
    """هل الخطأ رفض مفتاح (يتعالج بالتبديل) ولا رفض نهائي للتشغيل؟"""
    msg = str(exc or "")
    return any(marker in msg for marker in AUTH_MARKERS)


def _mark_gemini_down(why=""):
    _GEMINI_DOWN["seen"] = True
    _GEMINI_DOWN["why"] = str(why or "")[:160]


def _note_script_via_openrouter(exc):
    """يسجل في upload_errors.jsonl إن السكربت اتكتب بـOpenRouter بسبب عطل Gemini.

    اللوحة والتقرير اليومي بيقروا الملف ده، ولازم يبان إن الفيديو ده اتكتب
    بموديل تاني مش بموديل Gemini: النبرة والجودة بيختلفوا.
    """
    msg = str(exc or "")
    found = re.search(r"HTTP (\d{3})", msg)
    code = int(found.group(1)) if found else 0
    label = "Gemini %s" % code if code else "Gemini transient error"
    try:
        from autovideo import upload_log
        upload_log.log_upload_error(
            "script", {}, code, "SCRIPT VIA OPENROUTER \u2014 %s" % label,
            msg[:600])
    except Exception as e:
        print("TEXT: could not write the script fallback line (%s)"
              % type(e).__name__, flush=True)


def reset_down():
    """بداية تشغيل جديد: OpenRouter وGemini يبدأوا من الأول."""
    _DOWN.clear()
    _GEMINI_DOWN["seen"] = False
    _GEMINI_DOWN["why"] = ""
    _GEMINI_FLAKY["seen"] = False
    _GEMINI_FLAKY["why"] = ""


def down_roles():
    return set(_DOWN)


def _mark_down(role, permanent=False):
    if permanent or not role:
        _DOWN.update(ROLE_PROVIDERS)
    else:
        _DOWN.add(role)


def _json_span(text):
    """أول كائن JSON متوازن في النص، أو None.

    الموديلات بتحط كلام قبل الـJSON أو بعده، أو بتسيب سياج ``` في النص. الرد
    نفسه سليم، والرفض بتاعنا هو الغلط - فبنقطعه من أول قوس لآخر قوس مقفول
    بنفس المستوى، مع احترام النصوص والهروب جوه السلاسل.
    """
    start = -1
    for i, ch in enumerate(text):
        if ch in "{[":
            start = i
            break
    if start < 0:
        return None
    stack = []
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if not stack:
                return None
            stack.pop()
            if not stack:
                return text[start:i + 1]
    return None


def _json_from_text(txt):
    """JSON من نص الرد، مع أو بدون سياج ```json، أو وسط كلام حواليه."""
    clean = re.sub(r"^```(?:json)?|```$", "", str(txt or ""), flags=re.M).strip()
    result = None
    try:
        result = json.loads(clean)
    except (ValueError, TypeError):
        result = None
    if not isinstance(result, (dict, list)):
        span = _json_span(clean)
        if span is None:
            raise ValueError("no JSON object in the reply (%d chars)" % len(clean))
        result = json.loads(span)
    if not isinstance(result, (dict, list)):
        raise ValueError("OpenRouter returned unexpected JSON")
    return result


def _message_text(payload):
    """نص الرد من شكل OpenAI: choices[0].message.content."""
    choices = (payload or {}).get("choices") or []
    if not choices:
        raise OpenRouterTransientError("OpenRouter returned no choices")
    message = (choices[0] or {}).get("message") or {}
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise OpenRouterTransientError("OpenRouter returned no text")
    return content


def _post_within(http, url, headers, body, budget):
    """نداء HTTP بسقف على الساعة، مش على السوكيت.

    مهلة requests بتتحسب بين البايتات: مزوّد بيقطّر الرد بيفضل يفتح السوكيت
    ويعدّي الميزانية من غير ما يرمي Timeout. فبندي النداء لثريد ونستناه
    بالساعة: عدّى الميزانية = فشل، والثريد البطيء بيتساب لوحده (daemon).
    """
    box = {}

    def _run():
        try:
            box["r"] = http.post(url, headers=headers, json=body, timeout=budget)
        except BaseException as e:      # يتنقل للخيط اللي مستني
            box["e"] = e

    worker = threading.Thread(target=_run, daemon=True)
    worker.start()
    worker.join(budget)
    if worker.is_alive():
        raise OpenRouterTimeout(
            "OpenRouter timed out after %ds" % int(budget))
    if "e" in box:
        raise box["e"]
    return box["r"]


def openrouter(prompt, cfg=None, http=requests, sleep_fn=None, log=print,
               role=None, deadline=None):
    """نداء OpenRouter (متوافق مع OpenAI) بيرجع JSON.

    نفس سياسة Gemini: 429 على كل الموديلات = QuotaStop، 400/401/403 =
    PermanentError من غير إعادة، والباقي بيتعاد بعد مهل قصيرة ثم ينتقل
    للموديل اللي بعده. 404 معناه الموديل اتشال، فبندور على اللي بعده.
    """
    cfg = config.CFG if cfg is None else cfg
    sleep_fn = sleep_fn or time.sleep
    # الميزانية هنا، في المكان اللي كل نداء بيعدي عليه: أي مرحلة بتنادي
    # openrouter من غير ما تعدّي deadline بتاخد 25 ثانية برضه، فمفيش مرحلة
    # بتنسى الميزانية وتقعد دقايق على رد.
    budget = openrouter_budget(role)
    if deadline is None:
        deadline = time.monotonic() + budget
    key = openrouter_key(cfg)
    if not key:
        raise PermanentError("مفتاح OpenRouter غير موجود")
    models = openrouter_models(cfg, role)
    # نصيب كل موديل من ميزانية الدور: الموديل البطيء بياخد نصيبه ويسيب الدور
    # يكمل على اللي بعده، بدل ما موديل واحد يقتل التشغيل كله.
    per_model = max(5.0, budget / float(max(1, len(models))))
    attempts = len(RETRY_DELAYS) + 1
    headers = {"Authorization": "Bearer " + key, "X-Title": "autovideo"}
    last_error = None
    missing = []
    quota = []
    for model in models:
        model_start = time.monotonic()
        # JSON mode بيزوّد الالتزام بالشكل، ولو الموديل رفضه بنعيد من غيره مرة
        json_mode = True
        for attempt in range(attempts):
            body = {"model": model,
                    "messages": [{"role": "user", "content": prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            left = min(per_model - (time.monotonic() - model_start),
                       deadline - time.monotonic())
            if left <= 0:
                last_error = OpenRouterTimeout(
                    "OpenRouter model %s used its %.0fs slice" % (model, per_model))
                nxt = _next_model(models, model)
                log("OpenRouter model %s used its %.0fs slice%s"
                    % (model, per_model,
                       ", rotating to %s" % nxt if nxt else ", no model left"),
                    flush=True)
                break
            # السوكيت والثريد على نفس السقف: الباقي من ميزانية الدور، فنداء
            # المراجعة بياخد الـ90 بتاعته كاملة بدل ما يموت على 30.
            timeout = left
            try:
                r = _post_within(http, OPENROUTER_URL, headers, body, timeout)
                status = getattr(r, "status_code", None)
                text = str(getattr(r, "text", "") or "")
                if status == 429:
                    raise _ModelQuota("OpenRouter HTTP 429 for model %s" % model)
                if status == 404:
                    raise _ModelMissing("OpenRouter HTTP 404 for model %s" % model)
                if status == 400 and json_mode:
                    json_mode = False
                    log("OpenRouter model %s refused response_format (HTTP 400) - "
                        "retrying without JSON mode" % model, flush=True)
                    continue
                if 400 <= status < 500 and status not in (408, 425):
                    raise PermanentError("OpenRouter HTTP %s: %s" % (status, text[:150]))
                if status >= 500 or status in (408, 425):
                    raise OpenRouterTransientError("OpenRouter HTTP %s" % status)
                result = _json_from_text(_message_text(r.json()))
                from autovideo.script import writer   # مؤجل: writer بيستوردنا
                writer.note_model(model, role)
                if quota or missing:
                    log("OpenRouter answered from model %s (after %s)"
                        % (model, ", ".join(quota + missing)), flush=True)
                return result
            except (QuotaStop, PermanentError):
                raise
            except (requests.Timeout, OpenRouterTimeout) as e:
                # الموديل ده عدّى نصيبه: نقلب على اللي بعده بدل ما نقتل الدور.
                last_error = e
                nxt = _next_model(models, model)
                log("OpenRouter model %s timed out at %.0fs%s"
                    % (model, per_model,
                       ", rotating to %s" % nxt if nxt else ", no model left"),
                    flush=True)
                break
            except _ModelMissing as e:
                last_error = e
                missing.append(model)
                nxt = _next_model(models, model)
                log("OpenRouter model %s not available (HTTP 404)%s"
                    % (model, ", rotating to %s" % nxt if nxt else ", no model left"),
                    flush=True)
                break
            except _ModelQuota as e:
                last_error = e
                quota.append(model)
                nxt = _next_model(models, model)
                log("OpenRouter model %s out of quota (HTTP 429)%s"
                    % (model, ", rotating to %s" % nxt if nxt else ", no model left"),
                    flush=True)
                break
            except Exception as e:
                last_error = e
                if attempt + 1 < attempts:
                    delay = RETRY_DELAYS[attempt]
                    log("OpenRouter retry %d/%d (model=%s, %s) in %ds"
                        % (attempt + 1, len(RETRY_DELAYS), model, repr(e)[:120], delay),
                        flush=True)
                    sleep_fn(delay)
                else:
                    nxt = _next_model(models, model)
                    log("OpenRouter model %s failed all %d attempts (%s)%s"
                        % (model, attempts, repr(e)[:120],
                           ", rotating to %s" % nxt if nxt else ", no model left"),
                        flush=True)

    names = ", ".join(models)
    if quota and len(quota) + len(missing) == len(models):
        raise QuotaStop("OpenRouter quota exhausted (429) on %s" % ", ".join(quota))
    if missing and len(missing) == len(models):
        raise PermanentError("كل موديلات OpenRouter غير موجودة (%s): %s"
                             % (names, str(last_error)[:150]))
    if isinstance(last_error, OpenRouterTimeout):
        raise last_error
    raise OpenRouterTransientError("فشل OpenRouter بعد كل المحاولات (%s): %s"
                                   % (names, str(last_error)[:150]))


def _next_model(models, model):
    i = models.index(model) if model in models else -1
    return models[i + 1] if 0 <= i and i + 1 < len(models) else None


KEY_URL = "https://openrouter.ai/api/v1/key"
BUDGET_WARN_USED_PCT = 80   # 80% من حصة اليوم مستهلكة = تحذير وفيها لسه مساحة


def free_budget(cfg=None, http=requests):
    """(المستخدم، الحد) لطلبات الموديلات المجانية في اليوم، أو (None, None)."""
    key = openrouter_key(cfg)
    if not key:
        return None, None
    try:
        r = http.get(KEY_URL, headers={"Authorization": "Bearer " + key}, timeout=20)
        data = (r.json() or {}).get("data") or {}
        free = data.get("free_model_daily_requests") or {}
        used = free.get("used")
        limit = free.get("limit")
        if used is None or limit is None:
            return None, None
        return int(used), int(limit)
    except Exception:
        return None, None


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def log_budget(log=print, cfg=None, http=requests, where=""):
    """سطر واحد في اللوج بميزانية OpenRouter المجانية، وتحذير لو قربت تخلص."""
    used, limit = free_budget(cfg, http)
    if used is None or limit is None:
        _say(log, "OPENROUTER BUDGET: unknown%s"
             % (" (%s)" % where if where else ""))
        return None
    _say(log, "OPENROUTER BUDGET: used %d of %d free requests today%s"
         % (used, limit, " (%s)" % where if where else ""))
    left = limit - used
    # تحذير عند 80% مستهلك: بنقولها وفيها لسه مساحة نختار، مش بعد ما تخلص
    if limit and used * 100 >= limit * BUDGET_WARN_USED_PCT:
        _say(log, "OPENROUTER BUDGET: %d%% of today's free allowance used (%d of %d), "
             "%d left - still room to choose; a run that degrades after this is "
             "explainable" % (int(used * 100 / limit), used, limit, max(0, left)))
    return used, limit


CF_REVIEW_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
CF_REVIEW_MAX_TOKENS = 4096


def cloudflare_review(prompt, cfg=None, http=requests, log=print):
    """مراجعة الحقائق على Cloudflare Workers AI: مزوّد رابع لدور المراجعة بس.

    السبب: Gemini (والبديل بتاعه) بيرجّعوا أحيانًا "تدقيق" فيه ادعاء واحد على
    300 كلمة - مرور ساكن مش توثيق. النداء ده بيتنادى بس لما الرد الأول يبقى
    كده، وبيرجع dict الرد بعد فك الـJSON، أو None لو مفيش توكن أو مفيش رد صالح.
    التوكنات نفسها اللي الصور بتستخدمها: cf_pool أو cf_token/cf_account.
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        from autovideo.media import cf_image   # نفس مصدر توكنات Cloudflare
        creds = cf_image.pool(cfg)
    except Exception as e:
        log("REVIEW: cloudflare unavailable (%s)" % str(e)[:100], flush=True)
        return None
    if not creds:
        log("REVIEW: cloudflare skipped - no cf token in config", flush=True)
        return None
    model = str(cfg.get("cf_review_model") or CF_REVIEW_MODEL).strip() or CF_REVIEW_MODEL
    last = ""
    for tok, acc in creds:
        url = ("https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s"
               % (acc, model))
        try:
            r = http.post(url, headers={"Authorization": "Bearer " + tok,
                                        "Content-Type": "application/json"},
                          json={"messages": [{"role": "user", "content": prompt}],
                                "max_tokens": CF_REVIEW_MAX_TOKENS},
                          timeout=(15, 180))
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, str(e)[:100])
            continue
        code = getattr(r, "status_code", 0)
        if code == 429:
            last = "HTTP 429 (neurons or rate limit)"
            continue
        try:
            payload = r.json()
        except ValueError:
            last = "non-JSON reply (HTTP %s)" % code
            continue
        if not payload.get("success", True):
            errs = payload.get("errors") or [{}]
            last = str((errs[0] or {}).get("message") or "success=false")[:120]
            continue
        txt = str(((payload.get("result") or {}).get("response")) or "").strip()
        try:
            data = _json_from_text(txt)
        except (ValueError, TypeError):
            last = "reply is not JSON (%d chars)" % len(txt)
            continue
        if isinstance(data, dict):
            try:
                from autovideo.script import writer
                writer.note_model(model, "review")
            except Exception:
                pass
            log("REVIEW: cloudflare answered (%s)" % model, flush=True)
            return data
        last = "JSON is %s, not an object" % type(data).__name__
    log("REVIEW: cloudflare gave nothing usable (%s)" % last[:140], flush=True)
    return None


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# llama-3.3-70b: موديل نصي كبير على الطبقة المجانية، وعيلة تالتة خالص (مش
# Gemini ولا Nemotron ولا Llama بتاع Cloudflare) - رأي رابع فعلاً في المراجعة.
GROQ_REVIEW_MODEL = "llama-3.3-70b-versatile"
GROQ_REVIEW_MAX_TOKENS = 4096
GROQ_TIMEOUT = (15, 120)


def groq_key(cfg=None):
    """مفتاح Groq من الإعدادات أو من البيئة، أو "" لو مفيش."""
    cfg = config.CFG if cfg is None else cfg
    for k in ("groq_api_key", "groq_token", "groq_key"):
        v = str(cfg.get(k) or "").strip()
        if v:
            return v
    return str(os.environ.get("GROQ_API_KEY") or "").strip()


def groq_review(prompt, cfg=None, http=requests, log=print):
    """مراجعة الحقائق على Groq (طبقة مجانية): مزوّد خامس لدور المراجعة بس.

    نفس عقد cloudflare_review: بيرجع dict الرد بعد فك الـJSON، أو None. ومش
    بيرمي استثناء للنداء الفاشل - السلسلة كلها لازم تكمل لحد آخر مزوّد.
    """
    cfg = config.CFG if cfg is None else cfg
    key = groq_key(cfg)
    if not key:
        log("REVIEW: groq skipped - no groq_api_key in config or GROQ_API_KEY in env",
            flush=True)
        return None
    model = str(cfg.get("groq_review_model") or GROQ_REVIEW_MODEL).strip() or GROQ_REVIEW_MODEL
    try:
        r = http.post(GROQ_URL,
                      headers={"Authorization": "Bearer " + key,
                               "Content-Type": "application/json"},
                      json={"model": model,
                            "messages": [{"role": "user", "content": prompt}],
                            "max_tokens": GROQ_REVIEW_MAX_TOKENS,
                            "temperature": 0.2},
                      timeout=GROQ_TIMEOUT)
    except Exception as e:
        log("REVIEW: groq failed (%s: %s)" % (type(e).__name__, str(e)[:120]), flush=True)
        return None
    code = getattr(r, "status_code", 0)
    if code == 429:
        log("REVIEW: groq rate limited (HTTP 429)", flush=True)
        return None
    if code >= 400:
        log("REVIEW: groq HTTP %s (%s)" % (code, str(getattr(r, "text", ""))[:120]),
            flush=True)
        return None
    try:
        payload = r.json()
        txt = _message_text(payload)
        data = _json_from_text(txt)
    except Exception as e:
        log("REVIEW: groq gave nothing usable (%s: %s)"
            % (type(e).__name__, str(e)[:120]), flush=True)
        return None
    if not isinstance(data, dict):
        log("REVIEW: groq JSON is %s, not an object" % type(data).__name__, flush=True)
        return None
    try:
        from autovideo.script import writer
        writer.note_model(model, "review")
    except Exception:
        pass
    log("REVIEW: groq answered (%s)" % model, flush=True)
    return data


GEMINI_REVIEW_MODEL = "gemini-3.6-flash"
# 3.6-flash بيرد 503 ساعات؛ flash-lite هو اللي بيرد فعلاً، فبنقيس المخطط عليه كمان.
GEMINI_REVIEW_FALLBACKS = ("gemini-3.5-flash-lite",)
GEMINI_REVIEW_URL = ("https://generativelanguage.googleapis.com/v1beta/models/%s"
                     ":generateContent")
GEMINI_REVIEW_TIMEOUT = (15, 180)

# مخطط الرد للمراجعة: الشكل بس. الموديل ملزم يرجّع مشاهد بنصوص وقايمة ادعاءات
# كل واحد فيها نص وتقييم وإجراء ورقم مشهد. من غير المخطط، flash-lite بيرد
# بتدقيق فيه ادعاء واحد ونص حر - مرور ساكت مش توثيق.
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"narration": {"type": "string"}},
                "required": ["narration"],
            },
        },
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "confidence": {"type": "string",
                                   "enum": ["high", "medium", "low"]},
                    "action": {"type": "string",
                               "enum": ["kept", "softened", "removed"]},
                    "scene": {"type": "integer"},
                },
                "required": ["claim", "confidence", "action", "scene"],
            },
        },
    },
    "required": ["scenes", "claims"],
}


def _review_schema(floor):
    """المخطط، ولو عندنا حد أدنى للادعاءات بيتحط كـminItems."""
    schema = json.loads(json.dumps(REVIEW_SCHEMA))
    try:
        floor = int(floor or 0)
    except (TypeError, ValueError):
        floor = 0
    if floor > 0:
        schema["properties"]["claims"]["minItems"] = floor
    return schema


def gemini_review(prompt, cfg=None, http=requests, log=print):
    """مراجعة على Gemini بمخطط رد صريح (responseSchema) وموديل أكبر.

    المزوّد الأول بيمشي على gemini_model في الإعدادات، واللي بيشتغل فعلاً في
    المراجعة هو gemini-3.5-flash-lite - بيرد دايمًا وبيرجّع ادعاء واحد على
    300 كلمة. النداء ده بيستخدم gemini-3.6-flash (نفس المفتاح ونفس الكوتة
    المجانية) مع responseMimeType وresponseSchema، فالموديل ملزم بالشكل.
    """
    cfg = config.CFG if cfg is None else cfg
    key = str(cfg.get("gemini_key") or "").strip()
    if not key:
        _say(log, "REVIEW: gemini-schema skipped - no gemini_key in config")
        return None
    models = [str(cfg.get("gemini_review_model") or GEMINI_REVIEW_MODEL).strip()
              or GEMINI_REVIEW_MODEL]
    for m in GEMINI_REVIEW_FALLBACKS:
        if m not in models:
            models.append(m)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": _review_schema(cfg.get("review_floor")),
        },
    }
    r = None
    model = models[0]
    for model in models:
        try:
            r = http.post(GEMINI_REVIEW_URL % model,
                          headers={"x-goog-api-key": key,
                                   "Content-Type": "application/json"},
                          json=body, timeout=GEMINI_REVIEW_TIMEOUT)
        except Exception as e:
            _say(log, "REVIEW: gemini %s failed (%s: %s) - next model"
                 % (model, type(e).__name__, str(e)[:120]))
            r = None
            continue
        code = getattr(r, "status_code", 0)
        if code == 429:
            _say(log, "REVIEW: gemini %s rate limited (HTTP 429) - next model" % model)
            r = None
            continue
        if code >= 400:
            _say(log, "REVIEW: gemini %s HTTP %s (%s) - next model"
                 % (model, code, str(getattr(r, "text", ""))[:100]))
            r = None
            continue
        break
    if r is None:
        _say(log, "REVIEW: no gemini model answered with the schema (tried: %s)"
             % ", ".join(models))
        return None
    try:
        payload = r.json()
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        data = _json_from_text(text)
    except Exception as e:
        _say(log, "REVIEW: gemini %s gave nothing usable (%s: %s)"
             % (model, type(e).__name__, str(e)[:120]))
        return None
    if not isinstance(data, dict):
        _say(log, "REVIEW: gemini %s JSON is %s, not an object"
             % (model, type(data).__name__))
        return None
    _say(log, "REVIEW: gemini %s answered with a schema-constrained reply" % model)
    return data


def review_backups(cfg=None):
    """مزوّدو المراجعة البديلين بالترتيب بعد المزوّد الأول.

    السلسلة كاملة: المزوّد الأول (OpenRouter/Gemini) - Gemini بموديل أكبر -
    Cloudflare Workers AI - Groq. كل واحد بيتنادى بس لو اللي قبله مارجّعش
    تدقيق حقيقي.
    """
    return [("gemini-flash", gemini_review),
            ("cloudflare", cloudflare_review),
            ("groq", groq_review)]


def text(prompt, cfg=None, http=requests, sleep_fn=None, log=print, role=None):
    """نداء النص من المزوّدين: Gemini الأول، وOpenRouter بديل لما كوتة Gemini تخلص.

    الدوران على حاجتين: كوتة Gemini خلصت (QuotaStop)، أو مفتاحه اترفض
    (401/403/UNAUTHENTICATED). الاتنين عطل مزوّد، ومش منطقي إن تشغيل يموت عشانه
    وفيه مزوّد تاني شغال. أي غلط تاني (رد مش على الشكل، محتوى مرفوض) بيمشي زي
    الأول من غير دوران. ولو OpenRouter نفسه فشل بعد الكوتة، بنرجع QuotaStop -
    يعني نكمل بالسكربت اللي معانا زي السلوك القديم. ولو فشل بعد رفض المفتاح،
    بنرمي PermanentError بتقول السببين، لأن مفيش سكربت نكمل بيه.
    """
    cfg = config.CFG if cfg is None else cfg
    sleep_fn = sleep_fn or time.sleep
    from autovideo.script import writer   # استيراد مؤجل: writer بيستورد الملف ده
    role = str(role or "").strip()
    where = " for role %s" % role if role else ""

    def _gemini():
        try:
            return writer.gemini_only(prompt, cfg=cfg, http=http, sleep_fn=sleep_fn)
        except PermanentError as e:
            # مفتاح مرفوض = عطل مزوّد، مش نهاية التشغيل: نسجله عشان باقي
            # المراحل تروح على OpenRouter مباشرة، وبعدين نرميه للي فوق يقرر.
            if _is_auth_error(e):
                _mark_gemini_down(e)
            raise

    def _openrouter():
        return openrouter(prompt, cfg=cfg, http=http, sleep_fn=sleep_fn, log=log,
                          role=role,
                          deadline=time.monotonic() + openrouter_budget(role))

    def _answered(provider):
        log("TEXT: %s answered (%s)%s"
            % (provider, writer.last_model() or "unknown", where), flush=True)

    key = openrouter_key(cfg)
    # الدور المفضّل لـOpenRouter: بيبدأ هو، ولو وقع بأي شكل Gemini بيغطّي
    if key and role and role not in _DOWN and role_provider(role, cfg) == "openrouter":
        t0 = time.monotonic()
        try:
            result = _openrouter()
        except OpenRouterTimeout:
            _mark_down(role)
            log("TEXT: openrouter timed out after %ds%s - falling back to gemini "
                "(the call was abandoned after %.1fs)"
                % (int(openrouter_budget(role)), where, time.monotonic() - t0),
                flush=True)
            result = _gemini()
            _answered("gemini")
            return result
        except Exception as e:
            _mark_down(role, permanent=isinstance(e, PermanentError))
            log("TEXT: openrouter failed (%s: %s)%s - falling back to gemini (after %.1fs)"
                % (type(e).__name__, str(e)[:120], where,
                   time.monotonic() - t0), flush=True)
            result = _gemini()
            _answered("gemini")
            return result
        _answered("openrouter")
        return result
    if key and role and role in _DOWN:
        # الدور اتعلّم إنه واقع في التشغيل ده: مفيش نداء تاني ليه، وبنقولها
        log("TEXT: role %s is marked down for this run - using gemini directly"
            % role, flush=True)

    def _rotate(reason, gem_error):
        """Gemini مقدرش يرد (كوتة أو مفتاح مرفوض): OpenRouter هو الخطة."""
        try:
            rotated = _openrouter()
        except QuotaStop as e2:
            _mark_down(role)
            log("TEXT: both providers out of quota (%s / %s) - continuing short"
                % (str(gem_error)[:80], str(e2)[:80]), flush=True)
            if reason == "transient":
                raise gem_error
            raise
        except Exception as e2:
            _mark_down(role, permanent=isinstance(e2, PermanentError))
            log("TEXT: openrouter failed (%s: %s) - continuing short"
                % (type(e2).__name__, str(e2)[:120]), flush=True)
            if reason == "quota":
                raise QuotaStop("OpenRouter failed after Gemini quota: %s"
                                % str(e2)[:150])
            if reason == "transient":
                # المزوّدين واقعين: نفس نتيجة قبل التعديل (خطأ مؤقت)، بس بعد
                # ما OpenRouter أخد فرصته.
                raise gem_error
            raise PermanentError(
                "Gemini مرفوض (%s) وOpenRouter فشل: %s"
                % (str(gem_error)[:100], str(e2)[:120]))
        # OpenRouter رد، فالمشكلة مش آخر الكلام: الخطوات اللي بعدها مش لازم تقف
        errors.reset_quota()
        _answered("openrouter")
        return rotated

    t_gem = time.monotonic()
    if key and gemini_flaky():
        log("TEXT: Gemini returned a server error earlier in this run (%s) - "
            "using openrouter directly"
            % (_GEMINI_FLAKY["why"] or "5xx"), flush=True)
        return _rotate("transient", GeminiTransientError(
            _GEMINI_FLAKY["why"] or "Gemini 5xx"))
    if key and gemini_down():
        log("TEXT: the Gemini key was rejected earlier in this run (%s) - "
            "using openrouter directly" % (_GEMINI_DOWN["why"] or "auth error"),
            flush=True)
        return _rotate("auth", PermanentError(_GEMINI_DOWN["why"] or "auth error"))
    try:
        result = _gemini()
    except QuotaStop as e:
        if not key:
            raise
        log("TEXT: gemini out of quota (%s) - rotating to openrouter (after %.1fs)"
            % (str(e)[:120], time.monotonic() - t_gem), flush=True)
        return _rotate("quota", e)
    except PermanentError as e:
        # المفتاح الباطل مش نهاية التشغيل: ده عطل مزوّد زي الكوتة بالظبط،
        # وOpenRouter موجود يغطيه. رفض المحتوى بيفضل يوقف زي الأول.
        if not (key and _is_auth_error(e)):
            raise
        log("TEXT: gemini rejected the key (%s) - rotating to openrouter instead "
            "of stopping (after %.1fs)"
            % (str(e)[:120], time.monotonic() - t_gem), flush=True)
        return _rotate("auth", e)
    except GeminiTransientError as e:
        # 5xx من Gemini عطل مزوّد مش عيب في المحتوى: OpenRouter بياخد الدور.
        # قبل كده كان التشغيل بيموت هنا وفيه مزوّد تاني شغال (28 ديسمبر 2026).
        if not key:
            raise
        _mark_gemini_flaky(e)
        _note_script_via_openrouter(e)
        log("TEXT: gemini server error (%s) - rotating to openrouter instead of "
            "killing the run (after %.1fs)"
            % (str(e)[:120], time.monotonic() - t_gem), flush=True)
        return _rotate("transient", e)
    _answered("gemini")
    return result
