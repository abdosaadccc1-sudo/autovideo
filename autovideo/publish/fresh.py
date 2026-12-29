#!/usr/bin/env python3
"""علامة إن الفيديو اللي في work/ اتعمل في التشغيل ده، مش تشغيل قديم.

work/final.mp4 متسجل في الريبو، فأي تشغيل بيفشل قبل الرندر بيلاقي فيديو
تشغيل سابق جاهز في الشغل ويبعته على المنصات. العلامة دي بتتكتب بعد الرندر
بس، وبتشيل رقم التشغيل (GITHUB_RUN_ID)، والخطوات اللي بتنشر بتتأكد منها
قبل أي رفع.

  python -m autovideo.publish.fresh mark work/final.mp4    # بعد الرندر
  python -m autovideo.publish.fresh check work/final.mp4   # قبل النشر
"""
import json
import os
import sys

MARKER_NAME = ".run-id"

# النشر من artifact تشغيل تاني مقصود في مسار القصص: الرندر بيحصل في تشغيل،
# والنشر في تشغيل تاني من نفس الملف. العلم ده بيقول للحارس إن ده شرعي، بس
# مش بيتخطى حارس التشغيل القديم: علامة موجودة برقم تشغيل تاني لسه بتمنع.
ARTIFACT_ENV = "AV_ALLOW_ARTIFACT_PUBLISH"


def artifact_mode():
    return str(os.environ.get(ARTIFACT_ENV) or "").strip() in ("1", "true", "yes")


def marker_path(video):
    return os.path.join(os.path.dirname(os.path.abspath(video)), MARKER_NAME)


def current_run():
    return (os.environ.get("GITHUB_RUN_ID") or "").strip() or "local"


def mark(video):
    """يكتب علامة التشغيل جنب الفيديو. بيرجع 0 لو اتعملت."""
    if not os.path.isfile(video):
        print("FRESH: مفيش فيديو أعلّمه (%s)" % video, flush=True)
        return 1
    data = {"run": current_run(), "video": os.path.basename(video),
            "size": os.path.getsize(video)}
    try:
        with open(marker_path(video), "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError as e:
        print("FRESH: مش قادر أكتب العلامة: %s" % e, flush=True)
        return 1
    print("FRESH: الفيديو اتعلّم للتشغيل %s (%d بايت)" %
          (data["run"], data["size"]), flush=True)
    return 0


def reason(video):
    """ليه الفيديو مش من التشغيل ده؟ سلسلة فاضية معناها إنه سليم."""
    if not os.path.isfile(video):
        return "مفيش فيديو في التشغيل ده"
    p = marker_path(video)
    if not os.path.isfile(p):
        if artifact_mode():
            return ""
        return "مفيش علامة تشغيل جنب الفيديو"
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return "علامة التشغيل مش مقروءة"
    if not isinstance(d, dict):
        return "علامة التشغيل مش مقروءة"
    if d.get("run") != current_run():
        return "الفيديو اتعمل في تشغيل تاني (%s)" % (d.get("run") or "؟")
    return ""


def is_fresh(video):
    return reason(video) == ""


def main(argv):
    if len(argv) < 3 or argv[1] not in ("mark", "check"):
        print("usage: python -m autovideo.publish.fresh mark|check VIDEO")
        return 2
    video = argv[2]
    if artifact_mode():
        print("FRESH: نشر من artifact تشغيل تاني (مقصود: %s=1)" % ARTIFACT_ENV,
              flush=True)
    if argv[1] == "mark":
        return mark(video)
    why = reason(video)
    if why:
        print("SKIPPED: %s - مفيش نشر" % why, flush=True)
        return 1
    print("FRESH: الفيديو من التشغيل %s" % current_run(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
