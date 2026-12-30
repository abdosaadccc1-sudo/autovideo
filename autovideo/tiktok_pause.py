"""تيك توك موقوف بقرار المستخدم — سطر واحد في السجل، من غير أي فشل للسلوت.

عبده قال «سبها دلوقت» (٣٠ ديسمبر ٢٠٢٦). كل محاولات الرفع بتتخطى بهدوء،
والسجل بياخد سطر واحد بس: «تيك توك: موقوف بقرار المستخدم». مفيش فشل، ومفيش
annotation أحمر، والسلوت بيتقفل بنشر يوتيوب/فيسبوك/إنستجرام عادي.

للرجوع: AV_TIKTOK_PAUSED=0.
"""
import os

PAUSED = os.environ.get("AV_TIKTOK_PAUSED", "1") != "0"
LINE = "تيك توك: موقوف بقرار المستخدم"

_logged = False


def paused(log=None):
    """True لو تيك توك موقوف. بيكتب السطر مرة واحدة بس في العملية."""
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
