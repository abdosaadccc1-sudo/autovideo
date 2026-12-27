"""نشر حلقة قصص من ملف mp4 جاهز (مسار الـartifact) على المنصات.

مسار القصص بيرندر في تشغيل، والنشر بيحصل في تشغيل تاني من نفس الملف، فالملف
ده بياخد mp4 + عنوان ويستخدم **نفس رافعات المشروع** (نفس بيانات الاعتماد،
ونفس علامات "النتيجة غير مؤكدة") بدل ما يكتب رفع جديد.

    python -m autovideo.stories.publish_all --mp4 work/stories/x.mp4 \
        --title "قصة كذا" --platforms youtube --privacy public

المنصات: youtube (عام/غير مدرج حسب --privacy)، facebook (صفحة المشروع)،
tiktok (صندوق المسودات). إنستجرام مش هنا: قصص المشروع أطول من ٦٠ ثانية،
وقاعدة المشروع إن الأطول من ٦٠ ثانية بيتخطى إنستجرام بسطر واضح في اللوج.
"""
import argparse
import json
import pathlib
import subprocess
import sys

from autovideo import config
from autovideo.publish import facebook as facebook_mod
from autovideo.publish import youtube as youtube_mod
from autovideo.stories import publish as stories_publish

PLATFORMS = ("youtube", "facebook", "tiktok")


def job_for(title, topic="", tags=None):
    """مهمة رفع بالشكل اللي الرافعات بتقراه (عنوان + وصف + هاشتاجات)."""
    return {
        "title": str(title or "حكايات النور").strip()[:100],
        "description": stories_publish.description_for(title, topic),
        "tags": list(tags or ["قصص إسلامية", "حكايات النور", "قصص القرآن"])[:15],
        "kind": "stories",
    }


def publish(mp4, title, topic="", platforms=("youtube",), privacy="public",
            cfg=None, log=print):
    """يرفع على كل منصة مطلوبة. فشل منصة مايوقفش الباقي، والنتيجة dict."""
    cfg = config.CFG if cfg is None else cfg
    job = job_for(title, topic)
    st = {}

    def save(_st):
        return None

    def desc(j, _plat=None):
        return j["description"]

    out = {}
    for p in [str(x).strip().lower() for x in platforms if str(x).strip()]:
        if p not in PLATFORMS:
            log("PUBLISH: منصة مش معروفة %r - بتتخطى" % p)
            out[p] = "unknown"
            continue
        try:
            if p == "youtube":
                vid = youtube_mod.upload_youtube(job, str(mp4), privacy=privacy,
                                                 build_desc_fn=desc, cfg=cfg)
                out[p] = vid or False
            elif p == "facebook":
                out[p] = bool(facebook_mod.upload_facebook(
                    job, str(mp4), st=st, save_callback=save,
                    build_desc_fn=desc, cfg=cfg))
            else:
                # تيك توك في CI بيمشي من tiktok_ci (التوكن في سرّ الريبو)، و«post»
                # معناه رفع للإنبوكس كمسودة — مش نشر تلقائي.
                rc = subprocess.run([sys.executable, "-u", "-m",
                                     "autovideo.publish.tiktok_ci", "post", str(mp4)],
                                    timeout=1800).returncode
                out[p] = rc == 0
        except Exception as e:
            out[p] = "error: %s: %s" % (type(e).__name__, str(e)[:200])
        log("PUBLISH %s -> %s" % (p, out[p]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp4", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--topic", default="")
    ap.add_argument("--platforms", default="youtube")
    ap.add_argument("--privacy", default="public",
                    choices=["public", "unlisted", "private"])
    a = ap.parse_args(argv)
    mp4 = pathlib.Path(a.mp4)
    if not mp4.is_file():
        raise SystemExit("مفيش ملف: %s" % mp4)
    title = a.title
    manifest = mp4.with_suffix(".json")
    if not title and manifest.is_file():
        try:
            title = json.loads(manifest.read_text(encoding="utf-8")).get("title") or ""
        except Exception:
            title = ""
    res = publish(mp4, title or mp4.stem, topic=a.topic,
                  platforms=a.platforms.split(","), privacy=a.privacy)
    print("PUBLISH RESULT: " + json.dumps(res, ensure_ascii=False), flush=True)
    ok = any(v is True or (isinstance(v, str) and v and v != "unknown") for v in res.values())
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
