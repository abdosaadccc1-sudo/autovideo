#!/usr/bin/env python3
"""تشخيص رفع انستجرام: يجرب مقطع 20 ثانية ثم الفيديو الكامل ويطبع رد انستجرام."""
import json, os, re, subprocess, sys, requests
os.chdir(os.path.expanduser("~/autovideo"))
c = json.load(open("config.json", encoding="utf-8"))
tok, uid = c["page_token"], c["ig_user_id"]
ver = c.get("ig_api_version") or "v20.0"
ver = ver if str(ver).startswith("v") else "v" + str(ver)
g = "https://graph.facebook.com/" + ver
def attempt(path, label):
    r = requests.post(g + "/%s/media" % uid, data={"media_type": "REELS", "upload_type": "resumable", "access_token": tok}, timeout=60)
    print(label, "container:", r.status_code, r.text[:150] if r.status_code != 200 else "ok")
    if r.status_code != 200: return False
    j = r.json(); size = os.path.getsize(path)
    try:
        with open(path, "rb") as f:
            u = requests.post(j["uri"], headers={"Authorization": "OAuth " + tok, "offset": "0", "file_size": str(size)}, data=f, timeout=(30, 600))
        print(label, "upload:", u.status_code, u.text[:200], "| MB", round(size / 1048576, 1))
        return u.status_code in (200, 201, 202)
    except Exception as e:
        print(label, "upload ERR", type(e).__name__, str(e)[:100]); return False
src = "work/final.mp4.ig.mp4" if os.path.exists("work/final.mp4.ig.mp4") else "work/final.mp4"
print("الملف:", src, round(os.path.getsize(src) / 1048576, 1), "MB")
for t in (40, 80, 120):
    out = "work/ig_clip%d.mp4" % t
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-t", str(t), "-c", "copy", out])
    if not attempt(out, "[%d ثانية]" % t): break
