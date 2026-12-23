"""أنواع الأخطاء اللي بتحدد هل يتعاد المحاولة ولا لأ."""


class GeminiTransientError(Exception):
    """خطأ مؤقت من Gemini. يُعاد المحاولة."""


class QuotaStop(Exception):
    """الحصة خلصت. التقدم يتحفظ والتشغيل يتوقف."""


class PermanentError(Exception):
    """رفض نهائي أو بيانات تالفة. مفيش إعادة محاولة."""


# الكوتة اتقالت «خلصت» في التشغيل ده. الخطوات اللي بعدها بتستخدمها عشان ما
# تضيّعش وقت في نداءات محكوم عليها بالفشل، وتقولها في اللوج بدل ما تسكت.
_QUOTA = {"seen": False}


def note_quota():
    """يتسجل إن الكوتة خلصت في التشغيل الحالي."""
    _QUOTA["seen"] = True


def quota_exhausted():
    return bool(_QUOTA["seen"])


def reset_quota():
    """بداية تشغيل جديد: الكوتة مش معروفة إنها خلصت."""
    _QUOTA["seen"] = False
