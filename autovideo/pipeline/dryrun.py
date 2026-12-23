"""تشغيل الأذكار/الحكم/القرآن من غير أي نشر.

الوصف بيطلع فيديو، والنشر بيتحدد من إعدادات النشر. الموديول ده بيطفّي كل
أعلام النشر في نسخة من الإعدادات، عشان أي سطر واحد (زي سطر الـworkflow)
يشغّل أي مسار بأمان من غير ما يعدّل config.json على القرص.
"""
import os
import sys

from autovideo import config

# أعلام النشر في config.json (الفيديو والمسارات التانية بتقرا أسماء مختلفة)
PUBLISH_KEYS = ("upload_youtube", "upload_facebook", "upload_tiktok",
                "upload_instagram", "upload_yt", "upload_fb", "upload_tt",
                "upload_ig", "auto_publish")


def disable_publishing(cfg=None):
    """نسخة من الإعدادات وكل أعلام النشر فيها False."""
    cfg = config.CFG if cfg is None else cfg
    out = dict(cfg or {})
    for key in PUBLISH_KEYS:
        out[key] = False
    return out


def main(argv=None):
    """`python -m autovideo.pipeline.dryrun` بيطبع الأعلام اللي هتتطفّي."""
    cfg = config.load()
    out = disable_publishing(cfg)
    changed = sorted(k for k in PUBLISH_KEYS if cfg.get(k))
    print("DRY RUN: publishing off (%s)" % (", ".join(changed) or "no flags were set"))
    return 0 if out else 0


if __name__ == "__main__":
    sys.exit(main())
