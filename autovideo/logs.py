"""لوج عربي: تحويل رسائل الأخطاء لأقرب معنى مفهوم + إخفاء الأسرار.

كل سطر بيطلع من التشغيل بيمر من هنا، عشان لو المستخدم قرأ log.txt يفهم
اللي حصل من غير ما يشوف توكن أو مفتاح.
"""
import atexit
import re
import sys

from autovideo import config

ST = {"clip": "المقطع", "image": "الصورة", "audio": "الصوت"}
HTTP = {"402": "مطلوب دفع أو الرصيد خلص", "429": "طلبات كتير أوي", "503": "الخدمة مشغولة مؤقتاً",
        "500": "خطأ داخلي في الخدمة", "401": "المفتاح مش مقبول", "403": "ممنوع الوصول",
        "404": "الموديل مش موجود", "400": "طلب غير صالح"}
ETYPE = {"ConnectionError": "خطأ اتصال", "Timeout": "انتهاء مهلة", "ReadTimeout": "انتهاء مهلة القراءة",
         "ConnectTimeout": "انتهاء مهلة الاتصال", "HTTPError": "خطأ HTTP",
         "JSONDecodeError": "رد غير مفهوم (JSON)"}

ERRS = [
    (r"\('Connection aborted\.', ConnectionAbortedError\(103, 'Software caused connection abort'\)\)",
     "الاتصال اتقطع فجأة (غالباً النت ضعف أو الجهاز نام)"),
    (r"Gemini failed: HTTP (\d+)", lambda m: "فشل Gemini: HTTP %s - %s" % (m[1], HTTP.get(m[1], "خطأ غير معروف"))),
    (r"Read timed out", "انتهت مهلة القراءة"),
    (r"timed out", "انتهت المهلة"),
    (r"Connection refused", "الاتصال مرفوض"),
    (r"Max retries exceeded", "عدّى عدد المحاولات"),
    (r"Name or service not known|Failed to resolve", "مفيش اتصال بالنت (DNS)"),
]

RULES = [
    (r"Gemini bad response model=(\S+) try=(\d+)/(\d+): (\w+)",
     lambda m: "رد Gemini مش مفهوم (%s) - الموديل %s - المحاولة %s من %s" % (m[4], m[1], m[2], m[3])),
    (r"Gemini net error: (\w+)", lambda m: "خطأ اتصال بـ Gemini (%s)" % ETYPE.get(m[1], m[1])),
    (r"Image limit \((\d+)\); waiting (\d+)s\.\.\.",
     lambda m: "حد الصور (%s - %s) - هستنى %s ثانية" % (m[1], HTTP.get(m[1], "خطأ"), m[2])),
    (r"Script invalid: (.*) \(محاولة (\d+)/(\d+)\)", r"السيناريو مش سليم: \1 (محاولة \2 من \3)"),
    (r"Gemini error (\d+) model=(\S+) try=(\d+)/(\d+)",
     lambda m: "خطأ من Gemini رقم %s (%s) - الموديل %s - المحاولة %s من %s"
     % (m[1], HTTP.get(m[1], "خطأ غير معروف"), m[2], m[3], m[4])),
    (r"Transient error (\w+) at ([\w.]+):(\d+) in (\w+) \(attempt (\d+)/(\d+)\): (.*) - retry in (\d+)s",
     lambda m: "خطأ مؤقت (%s) في %s سطر %s داخل %s - محاولة %s من %s: %s - هعيد بعد %s ثانية"
     % (ETYPE.get(m[1], m[1]), m[2], m[3], m[4], m[5], m[6], _err(m[7]), m[8])),
    (r"Image scene (\d+) attempt (\d+)/(\d+) failed: HTTP (\d+)",
     lambda m: "فشل توليد صورة المشهد %s (محاولة %s من %s): HTTP %s - %s"
     % (m[1], m[2], m[3], m[4], HTTP.get(m[4], "خطأ غير معروف"))),
    (r"Image scene (\d+) attempt (\d+)/(\d+) failed: (.*)",
     lambda m: "فشل توليد صورة المشهد %s (محاولة %s من %s): %s" % (m[1], m[2], m[3], _err(m[4]))),
    (r"== STAGE DONE: concat \((\d+)s\)", r"== تمت مرحلة دمج المقاطع (\1 ثانية)"),
    (r"== STAGE DONE: (\w+) scene (\d+)/(\d+) \((\d+)s\)",
     lambda m: "== تمت مرحلة %s للمشهد %s/%s (%s ثانية)" % (ST.get(m[1], m[1]), m[2], m[3], m[4])),
    (r"== STAGE: new_job", "== مرحلة: بدء مهمة جديدة"),
    (r"== STAGE: concat", "== مرحلة: دمج المقاطع"),
    (r"== STAGE: (\w+) scene (\d+)/(\d+)", lambda m: "== مرحلة %s للمشهد %s/%s" % (ST.get(m[1], m[1]), m[2], m[3])),
    (r"^scene (\d+)/(\d+) done", r"المشهد \1/\2 خلص"),
    (r"Valid image saved: (.*)", r"تم حفظ الصورة: \1"),
    (r"TTS: edge-tts used for scene (\d+)", r"الصوت: اتستخدم edge-tts للمشهد \1"),
    (r"^KeyboardInterrupt", "تم الإيقاف يدوياً (KeyboardInterrupt)"),
    (r"Another run is active, exiting", "فيه تشغيل تاني شغال، هخرج"),
    (r"##### RUN START", "##### بداية التشغيل"),
    (r"##### RUN END rc=(-?\d+) total=(\d+)s", r"##### نهاية التشغيل (كود الخروج \1، المدة \2 ثانية)"),
    (r"Fact-check2: (\d+) wikipedia reference\(s\)", r"مراجعة الحقائق: \1 مرجع من ويكيبيديا"),
    (r"Fact-check2: (\d+) claims, (\d+) low", r"مراجعة الحقائق: \1 ادعاء، \2 منخفض الثقة"),
    (r"Fact-check2 skipped: bad response shape", "تخطي مراجعة الحقائق: شكل الرد غلط"),
    (r"Fact-check2 skipped: text shrank too much", "تخطي مراجعة الحقائق: النص قصر أوي"),
    (r"Fact-check2 skipped: (.*)", r"تخطي مراجعة الحقائق: \1"),
    (r"^Traceback \(most recent call last\):", "تفاصيل الخطأ (آخر استدعاء في الآخر):"),
    (r'^(\s*)File "(.*)", line (\d+), in (.*)', r'\1ملف "\2" سطر \3 في الدالة \4'),
    (r"^(\w+(?:Error|Exception|Timeout))(?:: (.*))?$",
     lambda m: "الخطأ الأخير: %s%s" % (ETYPE.get(m[1], m[1]), (" - " + _err(m[2])) if m[2] else "")),
]

_SECRET_WORDS = ("key", "secret", "token", "password")

# مفاتيح بتسمّي معرّفات مش أسرار: اسم موديل طويل أو اسم صوت بيبان زي توكن،
# وإخفاؤه في اللوج بيضيّع المعلومة اللي المستخدم محتاجها («rotating to ***»).
_IDENT_WORDS = ("model", "fallback", "voice", "rate")

# عائلات موديلات معروفة: بتتقري عادي حتى لو جت بره مفتاح اسمه model
_MODEL_RX = re.compile(r"^(?:models/)?(?:gemini|claude|gpt|llama|mistral|mixtral|"
                       r"qwen|deepseek|grok|phi|command|o[1-9])[-a-z0-9._:/]*$", re.I)


def _err(s):
    for p, r in ERRS:
        s = re.sub(p, r, s)
    return s


def ar(s):
    """يحوّل سطر إنجليزي معروف لسطر عربي مفهوم. غير المعروف بيرجع زي ما هو."""
    for p, r in RULES:
        t = re.sub(p, r, s)
        if t != s:
            return t
    return s


# توكن عريان (مش جوه مفتاح سرّي): حروف وأرقام ورموز المفاتيح، من غير مسافات
_TOKEN_RX = re.compile(r"^[A-Za-z0-9_\-\.=:+/]{20,}$")


def _looks_like_token(value):
    return bool(_TOKEN_RX.match(value))


def _is_model_name(value):
    return bool(_MODEL_RX.match(str(value or "").strip()))


def _walk(value, secret_key, out, min_len=8, ident_key=False):
    """يلم أي نص جوه الإعدادات، سواء كان مباشر أو جوه dict أو list.

    cf_pool قايمة dicts فيها token/account، وكانت بتتفوت لأن الشرط القديم
    كان isinstance(v, str) على المستوى الأول بس، فالتوكنات ما كانتش بتتحط في
    قايمة الحجب وكان أي repr(e) ممكن يطبعها في لوج GitHub بيحتفظ بيه.

    ident_key معناها إن المفتاح ده بيسمّي معرّف (موديل/صوت/سرعة): قيمته بتتحجب
    لو مكانها جوه مفتاح سرّي، لكن شكلها الطويل لوحده مش دليل إنها سر.
    """
    if isinstance(value, str):
        if len(value) >= min_len and (secret_key or
                                      (_looks_like_token(value)
                                       and not ident_key
                                       and not _is_model_name(value))):
            out.append(value)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            kk = str(k).lower()
            _walk(v, secret_key or any(w in kk for w in _SECRET_WORDS), out, min_len,
                  ident_key or any(w in kk for w in _IDENT_WORDS))
        return
    if isinstance(value, (list, tuple, set)):
        for v in value:
            _walk(v, secret_key, out, min_len, ident_key)


def secrets(cfg=None):
    """كل الأسرار في الإعدادات، بأي عمق، وبأي شكل (نص/قايمة/قاموس)."""
    cfg = config.CFG if cfg is None else cfg
    out = []
    _walk(cfg, False, out)
    # الأطول الأول عشان الحجب ما يسبش جزء من سر أطول
    return sorted(set(out), key=len, reverse=True)


def redact(text, cfg=None):
    """يشيل أي توكن أو مفتاح من النص قبل ما يتكتب في اللوج."""
    text = str(text)
    for s in secrets(cfg):
        text = text.replace(s, "***")
    return re.sub(r"([?&]key=)[^&\s]+", r"\1***", text)


class _Encoded:
    def __init__(self, f):
        self.f = f
        self.b = ""

    def write(self, s):
        self.b += s
        while "\n" in self.b:
            line, self.b = self.b.split("\n", 1)
            self.f.write(ar(line) + "\n")
        return len(s)

    def flush(self):
        self.f.flush()

    def __getattr__(self, n):
        return getattr(self.f, n)


def install_stderr():
    """stderr كله يعدي على الترجمة العربية (زي النسخة القديمة)."""
    e = _Encoded(sys.stderr)
    sys.stderr = e
    atexit.register(lambda: e.b and e.f.write(ar(e.b) + "\n"))
