#!/usr/bin/env python3
"""TikTok من GitHub Actions: توكن في سرّ الريبو، ورفع مسودة للإنبوكس.

التوكن بيتقرا من ملف tiktok_token.json في الريبو لو موجود، وإلا من السرّ
TIKTOK_TOKEN. وبعد أي refresh التوكن الجديد بيترجع للريبو في commit، لأن كل
refresh بيلغي الـrefresh token القديم - من غير الرجوع ده التوكن بيموت بعد أول
تشغيل. الـconcurrency في main.yml هو اللي بيمنع تشغيلين يعملوا refresh مع بعض.

  python -m autovideo.publish.tiktok_ci refresh
  python -m autovideo.publish.tiktok_ci post work/final.mp4
  python -m autovideo.publish.tiktok_ci verdict
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOKEN = os.path.join(ROOT, "tiktok_token.json")
RESULT = os.path.join(ROOT, ".tiktok_result.json")
CLI = os.path.join(HERE, "tiktok_cli.py")
IDENT = ["-c", "user.name=autovideo-bot",
         "-c", "user.email=autovideo@users.noreply.github.com"]
MSG = "tiktok: rotate token"


def say(msg):
    print("TIKTOK: " + msg, flush=True)


def result(**kw):
    try:
        with open(RESULT, "w", encoding="utf-8") as f:
            json.dump(kw, f)
    except OSError:
        pass


def _write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)


def seed():
    """يتأكد إن فيه tiktok_token.json: من الريبو، أو بيكتبه من السرّ."""
    if os.path.isfile(TOKEN):
        return "repo"
    raw = (os.environ.get("TIKTOK_TOKEN") or "").strip()
    if not raw:
        return ""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        if not (data.get("refresh_token") or data.get("access_token")):
            raise ValueError
    except ValueError:
        data = {"refresh_token": raw}
    _write_private(TOKEN, data)
    return "secret"


def keys():
    """client_key/client_secret: من tiktok.json، أو من السرّ TIKTOK_KEYS."""
    sys.path.insert(0, HERE)
    import tiktok_cli
    k = tiktok_cli.load(tiktok_cli.KEYS)
    # سر التطبيق لوحده: بيتغيّر من بوابة تيك توك، والسرّ الكامل (TIKTOK_KEYS)
    # بيتخزن ومابيتقراش تاني، فلو عندنا السرّ الجديد في سرّ مستقل بنركّبه على
    # client_key الموجود بدل ما نطلب السرّ الكامل. فاضي = زي ما هو.
    fresh = (os.environ.get("TIKTOK_CLIENT_SECRET") or "").strip()
    if fresh and isinstance(k, dict) and k.get("client_key"):
        k = dict(k)
        k["client_secret"] = fresh
        _write_private(tiktok_cli.KEYS, k)
        return True
    if isinstance(k, dict) and k.get("client_key") and k.get("client_secret"):
        return True
    raw = (os.environ.get("TIKTOK_KEYS") or "").strip()
    if not raw:
        return False
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        parts = raw.split(":")
        if len(parts) != 2:
            return False
        data = {"client_key": parts[0].strip(), "client_secret": parts[1].strip()}
    if not (data.get("client_key") and data.get("client_secret")):
        return False
    if fresh:
        data["client_secret"] = fresh
    _write_private(tiktok_cli.KEYS, data)
    return True


# مجلد الكاش اللي الـworkflow بيحفظه ويستعيده بين التشغيلات (.state-cache).
# التوكن بيتحفظ هنا مش في الريبو: الريبو بقى عام، وأي توكن متدفوع فيه معناه
# إن أي حد يقراه. الـworkflow بينسخ الملف من الكاش لمكانه قبل ما الكاش يتمسح.
CACHE_DIR = os.path.join(ROOT, ".state-cache")


def persist_token():
    """يحفظ التوكن المتجدد في كاش التشغيل بدل ما يدفعه للريبو."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        dest = os.path.join(CACHE_DIR, "tiktok_token.json")
        with open(TOKEN, encoding="utf-8") as src:
            data = src.read()
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(data)
    except OSError as e:
        say("حفظ التوكن في الكاش فشل: %s" % e)
        return False
    return True


def refresh():
    src = seed()
    if not src:
        say("مفيش توكن: لا ملف في الريبو ولا سرّ TIKTOK_TOKEN")
        result(stage="refresh", ok=False, reason="no token (repo file and secret both empty)")
        return 1
    if src == "secret":
        say("التوكن اتكتب من السرّ TIKTOK_TOKEN")
    if not keys():
        say("مفيش client_key/client_secret (tiktok.json أو سرّ TIKTOK_KEYS) - "
            "مش قادرين نجدد التوكن، والنشر هيقف بعد ساعتين")
        result(stage="refresh", ok=False, reason="no client credentials for refresh")
        return 1
    sys.path.insert(0, HERE)
    import tiktok_cli
    try:
        t = tiktok_cli.load(TOKEN) or {}
        if not t.get("refresh_token"):
            say("التوكن مفيهوش refresh_token - اعمله auth على الموبايل تاني")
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
    if not persist_token():
        say("التوكن اتجدد بس حفظه في الكاش فشل - التشغيل الجاي هيلاقي توكن ميت")
        result(stage="refresh", ok=False, reason="cache write failed")
        return 1
    say("التوكن اتجدد واتحفظ في كاش التشغيل (مش في الريبو)")
    result(stage="refresh", ok=True)
    return 0


def caption():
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


def _fresh():
    """وحدة علامة التشغيل (بتتقرا من نفس المجلد لو اتشغّل كسكربت)."""
    try:
        from autovideo.publish import fresh
        return fresh
    except ImportError:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import fresh
        return fresh


def post(video):
    if not os.path.isfile(video):
        say("مفيش فيديو في التشغيل ده - مفيش حاجة تتنشر")
        result(stage="post", ok=True, skipped=True, why="مفيش فيديو في التشغيل ده")
        return 0
    fresh = _fresh()
    why = fresh.reason(video)
    if why:
        # work/final.mp4 متسجل في الريبو: من غير الفحص ده تشغيل بيفشل قبل
        # الرندر بيبعت فيديو تشغيل قديم على TikTok.
        say("%s - مش بنرفع (SKIPPED)" % why)
        result(stage="post", ok=True, skipped=True, why=why)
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
    env.pop("TIKTOK_DIRECT_POST", None)   # مسودة في الإنبوكس، مش نشر مباشر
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
        # سطر الحجم/الحتة/العدد بيتطبع في tiktok_cli وبيتقفل هنا لأن النداء
        # بـcapture_output؛ بنطلّعه عشان الرفع الناجح يبان بحجمه في اللوج.
        for line in out.splitlines():
            if line.startswith("📤"):
                say(line.lstrip("📤 ").strip())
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
            say("اتخطى: %s" % (r.get("why") or "مفيش فيديو في التشغيل ده"))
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
