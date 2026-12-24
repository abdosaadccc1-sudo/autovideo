#!/usr/bin/env python3
"""TikTok من GitHub Actions: توكن بيدور في درايف، ورفع مسودة للإنبوكس.

التوكن مش في الأسرار عن قصد: كل refresh بيرجّع refresh token جديد ويلغي القديم،
والسرّ مايتحدّثش لوحده. فالتوكن بيتخزن كملف tiktok_token.json في درايف صاحبه
(نفس توكن الدرايف اللي في config.json)، وبيتقرا في أول التشغيل، وبيتعمل له
refresh فورًا، وبيترجع درايف بعد كده. تشغيل واحد بس في نفس الوقت
(concurrency في main.yml) عشان اتنين ما يعملوش refresh مع بعض.

  python -m autovideo.publish.tiktok_ci refresh
  python -m autovideo.publish.tiktok_ci post work/final.mp4
  python -m autovideo.publish.tiktok_ci verdict
"""
import json
import os
import re
import subprocess
import sys
import time

from autovideo.publish import drive

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOKEN = os.path.join(ROOT, "tiktok_token.json")
RESULT = os.path.join(ROOT, ".tiktok_result.json")
NAME = "tiktok_token.json"
CLI = os.path.join(HERE, "tiktok_cli.py")


def say(msg):
    print("TIKTOK: " + msg, flush=True)


def result(**kw):
    try:
        with open(RESULT, "w", encoding="utf-8") as f:
            json.dump(kw, f)
    except OSError:
        pass


def cfg():
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


def caption():
    """عنوان آخر فيديو من history.json، وإلا اسم ثابت."""
    try:
        with open(os.path.join(ROOT, "history.json"), encoding="utf-8") as f:
            h = json.load(f)
        rec = h[-1] if isinstance(h, list) and h else None
        if isinstance(rec, dict):
            t = str(rec.get("title") or "").strip()
            if t:
                return t[:150]
    except (OSError, ValueError, IndexError):
        pass
    return "تعلّم واكتشف"


def refresh():
    c = cfg()
    if not (c.get("drive_refresh_token") and c.get("yt_client_id")
            and c.get("yt_client_secret")):
        say("بيانات درايف ناقصة في config.json - مش قادرين نجيب التوكن")
        result(stage="refresh", ok=False, reason="drive credentials missing")
        return 1
    try:
        fid = drive.find_id(c, NAME)
    except drive.DriveError as e:
        say("درايف مش رادّ: %s" % e)
        result(stage="refresh", ok=False, reason="drive unreachable")
        return 1
    if not fid:
        say("مفيش %s في درايف - اعمله auth على الموبايل وارفعه مرة واحدة" % NAME)
        result(stage="refresh", ok=False, reason="token file missing in drive")
        return 1
    try:
        drive.download_to(c, fid, TOKEN)
    except drive.DriveError as e:
        say("تنزيل التوكن فشل: %s" % e)
        result(stage="refresh", ok=False, reason="token download failed")
        return 1
    # refresh فورًا قبل أي شغل طويل، وبعدين نرجّع التوكن الجديد درايف
    sys.path.insert(0, HERE)
    import tiktok_cli
    try:
        t = tiktok_cli.load(TOKEN) or {}
        if not t.get("refresh_token"):
            say("ملف التوكن في درايف مفيهوش refresh_token")
            result(stage="refresh", ok=False, reason="no refresh token")
            return 1
        tiktok_cli.token_request({"grant_type": "refresh_token",
                                  "refresh_token": t["refresh_token"]})
    except SystemExit as e:
        say("TikTok رفض الـrefresh: %s" % (e.code or ""))
        result(stage="refresh", ok=False, reason="refresh rejected")
        return 1
    except Exception as e:
        say("refresh وقع: %r" % (e,))
        result(stage="refresh", ok=False, reason="refresh error")
        return 1
    try:
        drive.store_file(c, NAME, TOKEN)
    except drive.DriveError as e:
        say("⚠️ التوكن اتجدد بس ترجّيعه درايف فشل: %s - التشغيل الجاي هيلاقي توكن ميت" % e)
        result(stage="refresh", ok=False, reason="store back failed")
        return 1
    say("التوكن اتجدد واتحفظ في درايف")
    result(stage="refresh", ok=True)
    return 0


def post(video):
    if not os.path.isfile(video):
        say("مفيش فيديو في التشغيل ده (%s) - مفيش حاجة تتنشر" % video)
        result(stage="post", ok=True, skipped=True)
        return 0
    if not os.path.isfile(TOKEN):
        say("مفيش توكن محلي - خطوة الجلب فشلت، مش بننشر")
        result(stage="post", ok=False, reason="no token")
        return 1
    dpath = os.path.join(ROOT, "tiktok_desc.txt")
    try:
        with open(dpath, "w", encoding="utf-8") as f:
            f.write(caption())
    except OSError:
        dpath = None
    env = dict(os.environ)
    env.pop("TIKTOK_DIRECT_POST", None)   # المسودة في الإنبوكس، مش نشر مباشر
    args = [sys.executable, "-u", CLI, video]
    if dpath:
        args.append(dpath)
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=1800, env=env)
    except subprocess.TimeoutExpired:
        say("الرفع عدّى المهلة - النتيجة غير مؤكدة")
        result(stage="post", ok=False, reason="timeout")
        return 1
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    m = re.search(r"publish_id:\s*(\S+)", out)
    pid = m.group(1) if m else None
    if p.returncode == 0:
        say("مسودة اترفعت للإنبوكس %s" % (pid or ""))
        result(stage="post", ok=True, publish_id=pid)
        return 0
    say("فشل الرفع (rc=%d): %s" % (p.returncode, out[-200:].replace("\n", " ")))
    result(stage="post", ok=False, reason="rc=%d" % p.returncode, tail=out[-200:])
    return 1


def verdict():
    try:
        with open(RESULT, encoding="utf-8") as f:
            r = json.load(f)
    except (OSError, ValueError):
        say("مفيش نتيجة مسجلة - خطوة TikTok ماشتغلتش")
        return 1
    if r.get("ok"):
        if r.get("skipped"):
            say("اتخطى: مفيش فيديو في التشغيل ده")
        elif r.get("publish_id"):
            say("تم: مسودة على TikTok %s" % r["publish_id"])
        else:
            say("تم: %s" % r.get("stage", ""))
        return 0
    say("فشل TikTok (%s): %s" % (r.get("stage"), r.get("reason")))
    return 1


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "refresh":
        return refresh()
    if cmd == "post":
        return post(argv[2] if len(argv) > 2 else os.path.join(ROOT, "work", "final.mp4"))
    if cmd == "verdict":
        return verdict()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
