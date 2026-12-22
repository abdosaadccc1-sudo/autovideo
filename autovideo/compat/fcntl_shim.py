"""بديل fcntl على ويندوز: نفس الأسماء، وقفل استشاري مش فعلي.

المشروع بيشتغل على لينكس (GitHub Actions وTermux) وعلى لابتوب ويندوز، وويندوز
مالوش موديول fcntl في المكتبة القياسية. الملف ده مكانه هنا جوه الحزمة، مش في
جذر الريبو: أي fcntl.py في الجذر بيغطي موديول بايثون القياسي على لينكس لأن
جذر الريبو بيبقى في sys.path، والقفل الحقيقي بيتحول لصمت.

الاستخدام في كل مكان:
    try:
        import fcntl
    except ImportError:
        from autovideo.compat import fcntl_shim as fcntl
"""

LOCK_EX = 2
LOCK_SH = 1
LOCK_UN = 8
LOCK_NB = 4


def flock(fd, operation):
    """قفل استشاري: على ويندوز مفيش قفل فعلي، والنداء بينجح دايمًا.

    بيقبل ملف مفتوح أو رقم ملف زي الموديول الحقيقي، وبيبلع العملية من غير ما
    يرمي، عشان الكود اللي بيتعامل مع OSError يفضل زي ما هو.
    """
    if hasattr(fd, "fileno"):
        fd = fd.fileno()
    return None


def lockf(fd, operation, length=0, start=0, whence=0):
    """نفس فكرة flock: موجودة عشان أي كود بيستخدم lockf يشتغل على ويندوز."""
    return flock(fd, operation)
