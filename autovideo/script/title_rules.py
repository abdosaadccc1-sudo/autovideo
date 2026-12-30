"""قواعد العنوان: الطول، القوسين، والعنصر الرقمي.

ليه: تقرير vidIQ على قناتنا (٣٠ ديسمبر) قال:
- عنوان أقل من ٥٠ حرف بيجيب **٠.٦×** المشاهدات المعتادة.
- قوسين في العنوان = **١.٤×**.
- رقم في العنوان = **١.١×**.

فالعنوان مش ذوق بس: الطول والعنصر الرقمي والقوسين بيفرقوا في المشاهدات فعلًا.
القواعد دي بتتكتب في برومبت الكاتب، وبتتراجع على العنوان اللي بيرجع قبل ما نكمل.

الطول: ٤٥ حرف على الأقل (سقف ٧٠ زي ما كان)، والقوسين والرقم مطلوبين.
لو الكاتب رجّع عنوان ناقص، بنعيد الطلب؛ ولو كرّر النقص، بنكمّل بالعنوان
الأطول ونسجل تحذير — العنوان الناقص مايوقفش النشر.
"""
import re

MIN_CHARS = 45
MAX_CHARS = 70

# أرقام عربية-هندية وفارسية ولاتينية: أي واحد فيهم بيتحسب عنصر رقمي.
_DIGITS = re.compile(r"[0-9\u0660-\u0669\u06F0-\u06F9]")
# أقواس عربية وإنجليزية (الدائرية والمربعة): أي واحد فيهم بيتحسب.
_BRACKETS = re.compile(r"[\(\)\[\]\u0028\u0029\uFF08\uFF09\u3010\u3011]")
_TASHKEEL = re.compile(r"[\u064B-\u0652\u0670\u0640\u06D6-\u06ED]")

RULES = ("العنوان: ٤٥ حرفا على الأقل وبحد أقصى ٧٠، وفيه قوسين (مثال: «(٣ حقائق)») "
         "وعنصر رقمي واحد على الأقل (عدد، رقم آية، سنة) لما ينفع، والكلمة المفتاحية "
         "الأساسية اللي الناس بتدوّر بيها في أول العنوان، وبدون مبالغة كاذبة.")


def length(title):
    """عدد حروف العنوان من غير تشكيل ولا مسافات زيادة."""
    t = _TASHKEEL.sub("", str(title or ""))
    return len(re.sub(r"\s+", " ", t).strip())


def has_brackets(title):
    return bool(_BRACKETS.search(str(title or "")))


def has_number(title):
    return bool(_DIGITS.search(str(title or "")))


def problems(title):
    """قايمة المشاكل في العنوان: short/long/no_brackets/no_number."""
    out = []
    n = length(title)
    if n < MIN_CHARS:
        out.append("short")
    if n > MAX_CHARS:
        out.append("long")
    if not has_brackets(title):
        out.append("no_brackets")
    if not has_number(title):
        out.append("no_number")
    return out


def ok(title):
    return not problems(title)


def describe(issues):
    """وصف عربي قصير للمشاكل، بيتطبع في اللوج وبيتبعت للكاتب في إعادة المحاولة."""
    words = {"short": "أقصر من %d حرف" % MIN_CHARS,
             "long": "أطول من %d حرف" % MAX_CHARS,
             "no_brackets": "مفيهوش قوسين",
             "no_number": "مفيهوش رقم"}
    return "، ".join(words[i] for i in issues if i in words)
