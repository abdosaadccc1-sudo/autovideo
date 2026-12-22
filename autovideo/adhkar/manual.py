"""معاينة / توليد / نشر ذكر واحد من اللوحة."""
import argparse
import os
import subprocess
import sys

from autovideo import config
from autovideo.adhkar import library, publish as adhkar_publish, reel, reel_video
from autovideo.publish import instagram

NAMES = {"yt": "يوتيوب", "fb": "فيسبوك", "ig": "إنستجرام", "tt": "تيك توك"}


def publish(key, video, title, desc, cfg, runner=subprocess.run):
    """ينشر على منصة واحدة. بيرجع True/False."""
    if key == "yt":
        return bool(adhkar_publish.publish_youtube(video, title[:95], desc))
    if key == "fb":
        return bool(adhkar_publish.publish_facebook(video, title, desc))
    if key == "ig":
        c = dict(cfg)
        c["ig_caption"] = desc
        return bool(instagram.upload_instagram_reel({}, video, c))
    path = os.path.join(config.BASE, "tiktok_desc.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(desc)
    return runner([sys.executable, "-u", os.path.join(config.BASE, "tiktok_upload.py"),
                   video, path], timeout=3600).returncode == 0


def main(argv=None, runner=subprocess.run):
    p = argparse.ArgumentParser()
    p.add_argument("--cat", type=int, required=True)
    p.add_argument("--dhikr", type=int, required=True)
    p.add_argument("--preview")
    p.add_argument("--platforms", default="")
    a = p.parse_args(sys.argv[1:] if argv is None else argv)

    cat = library.raw()[a.cat]
    item = next(x for x in cat["array"] if x.get("id") == a.dhikr)

    if a.preview:
        reel.make_image(cat["category"], reel.wrap_text_for_image(item["text"]),
                        item.get("count", 1), a.preview)
        return 0

    r = runner([sys.executable, "-u", "-m", "autovideo.adhkar.reel_video",
                "--cat", str(a.cat), "--dhikr", str(a.dhikr)],
               cwd=config.BASE, capture_output=True, text=True)
    print(r.stdout + r.stderr, flush=True)
    video = next((l[7:].strip() for l in r.stdout.splitlines() if l.startswith("VIDEO: ")), None)
    if r.returncode or not video:
        sys.exit("❌ فشل توليد الفيديو")

    keys = [k for k in a.platforms.split(",") if k in NAMES]
    if not keys:
        print("✅ اتحفظ على الجهاز بدون نشر")
        return 0

    cfg = config.CFG
    title = cat["category"]
    desc = (title + "\n\n" + item["text"])[:1800] + "\n\n#أذكار #إسلام"

    failed = []
    for k in keys:
        print("📤 جاري النشر على " + NAMES[k], flush=True)
        try:
            ok = publish(k, video, title, desc, cfg, runner=runner)
        except (Exception, SystemExit) as e:
            ok = False
            print(str(e)[:200])
        print(("✅ تم: " if ok else "❌ فشل أو غير مؤكد (راجع المنصة قبل الإعادة): ")
              + NAMES[k], flush=True)
        if not ok:
            failed.append(k)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
