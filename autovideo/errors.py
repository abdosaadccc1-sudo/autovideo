"""أنواع الأخطاء اللي بتحدد هل يتعاد المحاولة ولا لأ."""


class GeminiTransientError(Exception):
    """خطأ مؤقت من Gemini. يُعاد المحاولة."""


class QuotaStop(Exception):
    """الحصة خلصت. التقدم يتحفظ والتشغيل يتوقف."""


class PermanentError(Exception):
    """رفض نهائي أو بيانات تالفة. مفيش إعادة محاولة."""
