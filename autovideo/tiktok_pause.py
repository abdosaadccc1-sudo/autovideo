"""بوابة إيقاف تيك توك الاختيارية.

المستخدم وافق في ١ يناير ٢٠٢٧ على إرسال كل فيديو كمسودة TikTok Inbox
ليكمل نشرها بنفسه، فالافتراضي الآن هو التشغيل. لا يتوقف إلا صراحةً بـ
AV_TIKTOK_PAUSED=1.
"""
import os

PAUSED = os.environ.get("AV_TIKTOK_PAUSED", "0") == "1"
LINE = "تيك توك: موقوف بقرار المستخدم"

_logged = False


def paused(log=None):
    """True لو تيك توك موقوف صراحةً. بيكتب السطر مرة واحدة بس في العملية."""
    global _logged
    if not PAUSED:
        return False
    if not _logged:
        _logged = True
        (log or print)(LINE)
    return True


def wanted(cfg):
    """الإعداد طالب تيك توك وإحنا مش موقّفينه."""
    if not (cfg or {}).get("upload_tiktok"):
        return False
    return not paused()
