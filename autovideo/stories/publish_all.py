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
import os
import pathlib
import subprocess
import sys

from autovideo import config
from autovideo.publish import facebook as facebook_mod
from autovideo.publish import youtube as youtube_mod
from autovideo.stories import publish as stories_publish

PLATFORMS = ("youtube", "facebook", "tiktok")


def job_for(title, topic="", tags=None, thumb_text=""):
    """مهمة رفع بالشكل اللي الرافعات بتقراه (عنوان + وصف + هاشتاجات)."""
    job = {
        "title": str(title or "حكايات النور").strip()[:100],
        "description": stories_publish.description_for(title, topic),
        "tags": list(tags or ["قصص إسلامية", "حكايات النور", "قصص القرآن"])[:15],
        "kind": "stories",
    }
    if str(thumb_text or "").strip():
        # نص الغلاف لوحده؛ قالب الغلاف بيقسّمه سطرين بنفسه.
        job["thumb_text"] = str(thumb_text).strip()
    return job


def cover_thumb_fn(mp4, log=print):
    """مزوّد الغلاف: `cover.jpg` جنب الـmp4 -> قالب الغلاف المعتمد (band).

    محرك القصص بيرندر صورة غلاف مخصوصة جوّا الـartifact، فالنشر بياخدها زي ما
    هي بدل ما يقطّع فريم من الفيديو. لو مش موجودة بيرجع None: مفيش غلاف.
    """
    art = pathlib.Path(str(mp4)).with_name("cover.jpg")
    if not art.is_file() or art.stat().st_size == 0:
        log("COVER: مفيش cover.jpg جنب الفيديو - النشر بدون غلاف")
        return None
    out = pathlib.Path(str(mp4)).with_name("thumb.jpg")

    def fn(job):
        from autovideo.media import thumbnails
        path = thumbnails.art_thumbnail(job, str(art), out_path=str(out))
        log("COVER: %s (%d بايت)" % (path, os.path.getsize(path)))
        return path

    return fn


def publish(mp4, title, topic="", platforms=("youtube",), privacy="public",
            cfg=None, log=print, thumb_text=""):
    """يرفع على كل منصة مطلوبة. فشل منصة مايوقفش الباقي، والنتيجة dict."""
    cfg = config.CFG if cfg is None else cfg
    job = job_for(title, topic, thumb_text=thumb_text)
    thumb_fn = cover_thumb_fn(mp4, log)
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
                if vid and thumb_fn is not None:
                    # الغلاف بعد الرفع: يوتيوب بياخده بنداء منفصل على معرّف الفيديو.
                    log("THUMB youtube -> %s" % youtube_mod.set_thumbnail(job, vid, thumb_fn, cfg=cfg))
                out[p] = vid or False
            elif p == "facebook":
                out[p] = bool(facebook_mod.upload_facebook(
                    job, str(mp4), st=st, save_callback=save,
                    build_desc_fn=desc, cfg=cfg, thumb_fn=thumb_fn))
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


def has_arabic(text):
    """فيه حروف عربية؟ العنوان والكابشن لازم عرب، مش اسم ملف لاتيني."""
    return any("\u0600" <= ch <= "\u06ff" for ch in str(text or ""))


def resolve_title(a_title, mp4):
    """العنوان من --title أو من مانيفست الحلقة، وإلا فشل واضح.

    مفيش احتياطي من اسم الملف: `ashab-al-ukhdud-v2` اتنشر كعنوان على يوتيوب
    وفيسبوك لأن المانيفست مكانش فيه title. اسم الملف مش عنوان.
    """
    title = str(a_title or "").strip()
    manifest = pathlib.Path(str(mp4)).with_suffix(".json")
    if not title and manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception as exc:
            raise SystemExit("::error::مانيفست الحلقة مش مقروء (%s): %s"
                             % (manifest.name, repr(exc)[:160]))
        if isinstance(data, dict):
            title = str(data.get("title") or "").strip()
    if not title:
        raise SystemExit(
            "::error::مفيش عنوان عربي للحلقة: ضيف \"title\" في %s أو مرّر --title. "
            "مش بننشر اسم الملف كعنوان." % manifest.name)
    if not has_arabic(title):
        raise SystemExit(
            "::error::العنوان مفيهوش حروف عربية (%r) - مش بننشر نص لاتيني كعنوان."
            % title[:80])
    return title


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp4", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--topic", default="")
    ap.add_argument("--platforms", default="youtube")
    ap.add_argument("--privacy", default="public",
                    choices=["public", "unlisted", "private"])
    ap.add_argument("--thumb_text", default="",
                    help="نص الغلاف لوحده (فاضي = من العنوان)")
    a = ap.parse_args(argv)
    mp4 = pathlib.Path(a.mp4)
    if not mp4.is_file():
        raise SystemExit("مفيش ملف: %s" % mp4)
    title = resolve_title(a.title, mp4)
    res = publish(mp4, title, topic=a.topic,
                  platforms=a.platforms.split(","), privacy=a.privacy,
                  thumb_text=a.thumb_text)
    print("PUBLISH RESULT: " + json.dumps(res, ensure_ascii=False), flush=True)
    ok = any(v is True or (isinstance(v, str) and v and v != "unknown") for v in res.values())
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
