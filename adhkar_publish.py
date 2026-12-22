"""adhkar_publish.py — نشر فيديوهات الأذكار على يوتيوب وفيسبوك.

بيستخدم نفس مرفوعات المشروع في av/uploaders بدل الموديولين القديمين
(youtube_uploader / facebook_uploader) اللي مش موجودين في المشروع.

مفيش state بيتحفظ هنا: فيديو الأذكار بيتنشر مرة واحدة ومش بيتابع بعدها،
فبنمرر st=None عشان ما نلمسش state.json بتاع الفيديوهات الطويلة.
"""
import os

BASE = os.path.dirname(os.path.abspath(__file__))

# الأذكار بتنشر عام دايمًا، مهما كان إعداد privacy في config.json.
# لو عايزها private بدّل السطر ده لـ "private".
PRIVACY = "public"

# نفس تاجات المرفوع القديم
TAGS = ["أذكار", "إسلام", "shorts"]


def _job(title, desc):
    return {"title": str(title or "")[:100],
            "description": str(desc or ""),
            "tags": list(TAGS),
            "hashtags": [],
            "chapters": [],
            "sources": []}


def _fixed_desc(desc):
    """الوصف اللي بيتنشر هو النص اللي جاي بالحرف، من غير أي إضافات."""
    text = str(desc or "")
    return lambda job, plat=None: text


def publish_youtube(path, title, desc, log=print):
    """بيرجع id الفيديو أو None. الفشل بيتكتب في اللوج ومش بيرمي استثناء."""
    import uploaders
    job = _job(title, desc)
    try:
        vid = uploaders.upload_youtube(job, path, st=None, save_callback=None,
                                       build_desc_fn=_fixed_desc(desc),
                                       privacy=PRIVACY)
    except Exception as e:
        log("❌ يوتيوب فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
        return None
    if not vid:
        log("❌ يوتيوب: الرفع ما رجعش id — راجع يوتيوب ستوديو قبل أي إعادة")
        return None
    log("✅ يوتيوب: %s" % vid)
    return vid


def publish_facebook(path, title, desc, log=print):
    """بيرجع id الفيديو أو None. الفشل بيتكتب في اللوج ومش بيرمي استثناء."""
    import uploaders
    job = _job(title, desc)
    try:
        vid = uploaders.upload_facebook(job, path, st=None, save_callback=None,
                                        build_desc_fn=_fixed_desc(desc),
                                        attach_thumb=False)
    except Exception as e:
        log("❌ فيسبوك فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
        return None
    if not vid:
        log("❌ فيسبوك: الرفع ما رجعش id — راجع الصفحة قبل أي إعادة")
        return None
    log("✅ فيسبوك: %s" % vid)
    return vid
