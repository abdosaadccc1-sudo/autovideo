"""توقيت القاهرة في مكان واحد.

`zoneinfo` محتاج tzdata، وtzdata مش مضمون في كل بيئة تشغيل. لو فشلت، السقوط
الطبيعي هو ساعة الـrunner، والـrunner في CI بيبقى UTC - يعني سلوت 05:30
بيتحسب 03:30، ونوع الكاروسيل بيتقلب من أذكار لآية في صمت.

عشان كده السقوط هنا صريح: UTC+2 (توقيت القاهرة القياسي) بدل ساعة الـrunner.
"""
from datetime import timedelta, timezone

# توقيت القاهرة القياسي. الصيف (+3) بيتحسب من tzdata؛ السقوط ده للحالة اللي
# tzdata فيها مش موجودة أصلاً، و+2 أقرب من UTC.
FALLBACK_OFFSET_HOURS = 2


def cairo_tz():
    """منطقة توقيت القاهرة، أو UTC+2 لو مفيش tzdata."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Africa/Cairo")
    except Exception:
        return timezone(timedelta(hours=FALLBACK_OFFSET_HOURS))
