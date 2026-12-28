"""نشر حلقة «حكايات النور» على يوتيوب من مسار القصص.

مسار القصص مكانش بينشر خالص: بيرندر mp4 ويرفعه artifact. الموديول ده
بيستخدم نفس رافع اليوتيوب اللي الفيديوهات العادية بتستخدمه، فالبيانات
والتوكن واحد، والفرق الوحيد إن العنوان والوصف جايين من الحلقة نفسها.
"""

# التشغيل اليومي: الوركفلو بيبعت mode=gemini وpublish=true من غير أي مدخلات،
# فالحلقة الجديدة بتتكتب وتتنشر public على طول.
from autovideo import config


def description_for(title, topic="", note=""):
    parts = [str(title or "").strip()]
    if str(topic or "").strip():
        parts.append("الموضوع: " + str(topic).strip())
    if str(note or "").strip():
        parts.append(str(note).strip())
    parts.append("من سلسلة «حكايات النور» — قصص إسلامية قصيرة.")
    parts.append("#حكايات_النور #قصص_إسلامية #shorts")
    return "\n\n".join([p for p in parts if p])


def publish_episode(mp4, title, topic="", tags=None, privacy="public",
                    cfg=None, log=print, cover_path=None, thumbnail_status=None):
    """يرفع الحلقة ويطبّق الغلاف الذي أنتجه مسار القصص على يوتيوب."""
    from autovideo.publish import youtube
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("yt_refresh_token"):
        log("PUBLISH: مفيش yt_refresh_token في الإعدادات - مفيش نشر")
        return None
    job = {
        "title": (str(title or "حكايات النور").strip())[:100],
        "description": description_for(title, topic),
        "tags": list(tags or ["قصص إسلامية", "حكايات النور", "قصص القرآن"])[:15],
    }
    vid = youtube.upload_youtube(
        job, str(mp4), privacy=privacy,
        build_desc_fn=lambda j, plat: j["description"], cfg=cfg)
    if vid:
        log("PUBLISH: https://youtu.be/%s" % vid)
        thumb_ok = False
        if cover_path:
            # الغلاف اتولد قبل النشر؛ ارفعه بعد الحصول على video_id.
            # فشل الغلاف لا يعيد رفع الفيديو ولا يحوّل نشره الناجح إلى فشل.
            thumb_ok = bool(youtube.set_thumbnail(
                job, vid, lambda _job: str(cover_path), cfg=cfg))
            log("THUMBNAIL: %s" % ("uploaded" if thumb_ok else "failed"))
        else:
            log("THUMBNAIL: no generated cover; YouTube default retained")
        if thumbnail_status is not None:
            thumbnail_status["attempted"] = bool(cover_path)
            thumbnail_status["uploaded"] = thumb_ok
    else:
        log("PUBLISH: الرفع خلص من غير معرّف - راجع يوتيوب ستوديو")
        if thumbnail_status is not None:
            thumbnail_status["attempted"] = bool(cover_path)
            thumbnail_status["uploaded"] = False
    return vid

# كل حلقة جديدة بتتنشر public من غير أي مدخلات يدوية.
# التشغيل الجاري: مفتاح Gemini من السرّ المفرد، والنشر public افتراضيًا.
# إعادة التشغيل بعد تدوير توكن يوتيوب (التوكن القديم كان ملغي فالرفع وقع).
