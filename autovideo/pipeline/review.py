"""مراجعة السكربت قبل بناء الفيديو.

المحتوى الديني ما ينفعش يتنشر بحديث غلط أو تفصيلة غلط، فمرحلة "script" بتوقف
البناء بعد كتابة السكربت وتطبع مراجعة تتقري في اللوج في نظرة، وبتكتب نفس
المراجعة في ملف الوركفلو بترفعه كأرتيفاكت عشان تتقري من غير اللوج.
"""
import os

from autovideo import config

REVIEW_FILE = "script_review.md"


def review_text(job):
    """بلوك المراجعة اللي بيتطبع في اللوج: موضوع، عنوان، عدد المشاهد، النص كله."""
    scenes = job.get("scenes") or []
    lines = ["", "==== SCRIPT REVIEW ====",
             "TOPIC: " + str(job.get("topic") or ""),
             "TITLE: " + str(job.get("title") or ""),
             "SCENES: %d" % len(scenes)]
    for i, sc in enumerate(scenes):
        lines.append("%2d. %s" % (i + 1, str(sc.get("narration") or "").strip()))
    lines.append("==== END SCRIPT REVIEW ====")
    return "\n".join(lines)


def write(job, path=None):
    """يكتب المراجعة كملف Markdown ويرجع مساره."""
    path = path or os.path.join(config.BASE, REVIEW_FILE)
    scenes = job.get("scenes") or []
    out = ["# مراجعة السكربت قبل البناء", "",
           "- **الموضوع:** " + str(job.get("topic") or ""),
           "- **العنوان:** " + str(job.get("title") or ""),
           "- **عدد المشاهد:** %d" % len(scenes), ""]
    if job.get("description"):
        out += ["## الوصف", "", str(job["description"]), ""]
    out += ["## التعليق مشهد مشهد", ""]
    for i, sc in enumerate(scenes):
        out.append("**%d.** %s" % (i + 1, str(sc.get("narration") or "").strip()))
        out.append("")
    if job.get("sources"):
        out += ["## المصادر", ""]
        out += ["- " + str(s) for s in job["sources"]]
        out.append("")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path
