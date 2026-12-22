#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""معاينة / توليد / نشر ذكر واحد من اللوحة"""
import argparse, json, os, subprocess, sys
import adhkar_reel, adhkar_reel_video as reel
import adhkar_publish

BASE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"yt": "يوتيوب", "fb": "فيسبوك", "ig": "إنستجرام", "tt": "تيك توك"}

def publish(key, video, title, desc, cfg):
    c = dict(cfg)
    if key == "yt":
        return adhkar_publish.publish_youtube(video, title[:95], desc)
    if key == "fb":
        return adhkar_publish.publish_facebook(video, title, desc)
    if key == "ig":
        from instagram_drive_uploader import upload_instagram_reel
        c["ig_caption"] = desc
        return upload_instagram_reel({}, video, c)
    path = os.path.join(BASE, "tiktok_desc.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(desc)
    return subprocess.run([sys.executable, "-u", os.path.join(BASE, "tiktok_upload.py"), video, path], timeout=3600).returncode == 0

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cat", type=int, required=True)
    p.add_argument("--dhikr", type=int, required=True)
    p.add_argument("--preview")
    p.add_argument("--platforms", default="")
    a = p.parse_args()
    with open(os.path.join(BASE, "adhkar_raw_1.json"), encoding="utf-8") as f:
        cat = json.load(f)[a.cat]
    item = next(x for x in cat["array"] if x.get("id") == a.dhikr)
    if a.preview:
        adhkar_reel.make_image(cat["category"], reel.wrap_text_for_image(item["text"]), item.get("count", 1), a.preview)
        return
    r = subprocess.run([sys.executable, "-u", os.path.join(BASE, "adhkar_reel_video.py"), "--cat", str(a.cat), "--dhikr", str(a.dhikr)],
                       cwd=BASE, capture_output=True, text=True)
    print(r.stdout + r.stderr, flush=True)
    video = next((l[7:].strip() for l in r.stdout.splitlines() if l.startswith("VIDEO: ")), None)
    if r.returncode or not video:
        sys.exit("❌ فشل توليد الفيديو")
    keys = [k for k in a.platforms.split(",") if k in NAMES]
    if not keys:
        print("✅ اتحفظ على الجهاز بدون نشر")
        return
    with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    title = cat["category"]
    desc = (title + "\n\n" + item["text"])[:1800] + "\n\n#أذكار #إسلام"
    failed = []
    for k in keys:
        print("📤 جاري النشر على " + NAMES[k], flush=True)
        try:
            ok = publish(k, video, title, desc, cfg)
        except (Exception, SystemExit) as e:
            ok = False
            print(str(e)[:200])
        print(("✅ تم: " if ok else "❌ فشل أو غير مؤكد (راجع المنصة قبل الإعادة): ") + NAMES[k], flush=True)
        if not ok:
            failed.append(k)
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
