#!/usr/bin/env python3
"""TikTok من GitHub Actions: توكن في سرّ الريبو، ورفع مسودة للإنبوكس.

التوكن بيتقرا من ملف tiktok_token.json في الريبو لو موجود، وإلا من السرّ
TIKTOK_TOKEN. وبعد أي refresh التوكن الجديد بيترجع للريبو في commit، لأن كل
refresh بيلغي الـrefresh token القديم - من غير الرجوع ده التوكن بيموت بعد أول
تشغيل. الـconcurrency في main.yml هو اللي بيمنع تشغيلين يعملوا refresh مع بعض.

  python -m autovideo.publish.tiktok_ci refresh
  python -m autovideo.publish.tiktok_ci post work/final.mp4
  python -m autovideo.publish.tiktok_ci publish work/final.mp4   # نشر تلقائي
  python -m autovideo.publish.tiktok_ci check                   # فحص بدون نشر
  python -m autovideo.publish.tiktok_ci auth-link                # لينك موافقة video.publish
  python -m autovideo.publish.tiktok_ci auth-code "<redirect>"   # استبدال الكود بتوكن
  python -m autovideo.publish.tiktok_ci verdict
"""
import json
import os
import re
import subprocess
import sys
import time

try:
    from autovideo import tiktok_pause
except ImportError:  # تشغيل مباشر بالمسار مش بـ -m
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    from autovideo import tiktok_pause

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TOKEN = os.path.join(ROOT, "tiktok_token.json")
RESULT = os.path.join(ROOT, ".tiktok_result.json")
CLI = os.path.join(HERE, "tiktok_cli.py")
STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
STATUS_DONE = ("PUBLISH_COMPLETE", "FAILED", "PUBLISH_FAILED")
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


# كابشن تيك توك (طلب المستخدم ٢٧ ديسمبر): عنوان الفيديو كسطر تشويقي،
# سطر معنى، سطر القناة، وهاشتاجات ثابتة + هاشتاج الموضوع لو معروف.
HASHTAGS = "#حكايات_النور #قصص_قرآنية #قصص_إسلامية #قصص_القرآن"
MEANING = "مش مجرد قصة — دي رسالة في القدرة الإلهية."
CHANNEL = "قصة جديدة كل يوم على «حكايات النور» 🌙"
CAPTION_MAX = 2200
_AR_LETTERS = re.compile(r"[^\u0621-\u064A0-9_]+")


def _topic_tag(rec):
    """هاشتاج من موضوع الفيديو: «أصحاب الكهف» -> «أصحاب_الكهف»."""
    raw = ""
    if isinstance(rec, dict):
        raw = str(rec.get("topic") or "").strip()
    if not raw:
        return ""
    words = raw.split()[:3]
    tag = _AR_LETTERS.sub("_", "_".join(words)).strip("_")
    tag = re.sub(r"_{2,}", "_", tag)
    return ("#" + tag[:30]) if tag else ""


def caption():
    """الكابشن الكامل: عنوان + معنى + القناة + هاشتاجات."""
    title, tag = "", ""
    try:
        with open(os.path.join(ROOT, "history.json"), encoding="utf-8") as f:
            h = json.load(f)
        rec = h[-1] if isinstance(h, list) and h else None
        if isinstance(rec, dict):
            title = str(rec.get("title") or "").strip()
            tag = _topic_tag(rec)
    except (OSError, ValueError, IndexError):
        title = ""
    if not title:
        title = "تعلّم واكتشف"
    tags = HASHTAGS if not tag else ("#حكايات_النور " + tag + " " + HASHTAGS.split(" ", 1)[1])
    parts = [title[:300], MEANING, CHANNEL, tags]
    return ("\n\n".join(parts))[:CAPTION_MAX]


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
        # ::warning:: عشان التخطي يبان في ملخص التشغيل والأنتيشنز، مش سطر في اللوج.
        say("::warning::TIKTOK: %s - مش بنرفع (SKIPPED)" % why)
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


def _scope():
    """الصلاحيات اللي التوكن اتمنح بيها. video.publish هي مفتاح النشر المباشر."""
    sys.path.insert(0, HERE)
    import tiktok_cli
    t = tiktok_cli.load(TOKEN) or {}
    return str(t.get("scope") or "")


def post_status(publish_id):
    """حالة البوست من تيك توك: PROCESSING_UPLOAD / PUBLISH_COMPLETE / FAILED."""
    import requests
    sys.path.insert(0, HERE)
    import tiktok_cli
    t = tiktok_cli.load(TOKEN) or {}
    at = t.get("access_token")
    if not at or not publish_id:
        return {}
    try:
        r = requests.post(STATUS_URL, timeout=30, json={"publish_id": publish_id},
                          headers={"Authorization": "Bearer " + str(at),
                                   "Content-Type": "application/json; charset=UTF-8"})
        j = r.json()
    except Exception as e:
        return {"error": repr(e)[:200]}
    err = (j.get("error") or {}).get("code")
    d = j.get("data") or {}
    out = {"http": r.status_code, "status": d.get("status"),
           "fail_reason": d.get("fail_reason"),
           "post_ids": (d.get("publicaly_available_post_id")
                        or d.get("publicly_available_post_id"))}
    if err and err != "ok":
        out["error"] = err
    return out


def publish(video, wait=8, gap=15):
    """نشر على تيك توك من غير ما يوقف أي منصة تانية.

    مباشر لو التوكن معاه video.publish؛ وإلا مسودة في الإنبوكس زي الأول.
    النتيجة بتتكتب في .tiktok_result.json ومعاها publish_id وحالة الرفع.
    """
    if not os.path.isfile(video):
        say("مفيش فيديو في التشغيل ده - مفيش نشر على TikTok")
        result(stage="publish", ok=False, reason="no video file")
        return 1
    fresh = _fresh()
    why = fresh.reason(video)
    if why:
        say("%s - مش بنشر (SKIPPED)" % why)
        result(stage="publish", ok=True, skipped=True, why=why)
        return 0
    if not os.path.isfile(TOKEN):
        seed()
    if not os.path.isfile(TOKEN):
        say("مفيش توكن - مفيش نشر على TikTok")
        result(stage="publish", ok=False, reason="no token")
        return 1
    # سياسة المشروع: Inbox Draft فقط. وجود video.publish في التوكن لا يغيّر القرار.
    direct = False
    say("وضع النشر: مسودة في الإنبوكس فقط (النشر العام محظور في AutoVideo)")
    dpath = os.path.join(ROOT, "tiktok_desc.txt")
    try:
        with open(dpath, "w", encoding="utf-8") as f:
            f.write(caption())
    except OSError:
        dpath = None
    env = dict(os.environ)
    env.pop("TIKTOK_DIRECT_POST", None)  # لا نسمح بالنشر المباشر حتى لو كان مفعّلًا خارجيًا
    args = [sys.executable, "-u", CLI, video]
    if dpath:
        args.append(dpath)
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=1800, env=env)
    except subprocess.TimeoutExpired:
        say("الرفع عدّى المهلة - النتيجة غير مؤكدة")
        result(stage="publish", ok=False, reason="timeout",
               mode="direct" if direct else "draft")
        return 1
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    m = re.search(r"publish_id:\s*(\S+)", out)
    pid = m.group(1) if m else None
    if p.returncode != 0 or not pid:
        say("فشل النشر (rc=%d): %s" % (p.returncode, out[-300:].replace("\n", " ")))
        result(stage="publish", ok=False, mode="direct" if direct else "draft",
               reason="rc=%d" % p.returncode, tail=out[-300:])
        return 1
    st = {}
    for _ in range(max(1, wait)):
        st = post_status(pid)
        if st.get("status") in STATUS_DONE:
            break
        time.sleep(gap)
    say("publish_id %s - الحالة %s %s" % (pid, st.get("status") or "؟",
                                          st.get("fail_reason") or ""))
    ok = st.get("status") != "FAILED" and not st.get("error")
    result(stage="publish", ok=ok, publish_id=pid,
           mode="direct" if direct else "draft", status=st.get("status"),
           post_ids=st.get("post_ids"), fail_reason=st.get("fail_reason"),
           status_error=st.get("error"))
    return 0 if ok else 1


def check():
    """فحص من غير نشر: التوكن شغال؟ إيه الصلاحيات؟ إيه مستويات الخصوصية المسموحة؟"""
    import requests
    sys.path.insert(0, HERE)
    import tiktok_cli
    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "run": os.environ.get("GITHUB_RUN_ID") or ""}
    src = seed()
    out["token_source"] = src
    out["keys_ok"] = bool(keys())
    if src:
        try:
            t = tiktok_cli.load(TOKEN) or {}
            out["has_refresh_token"] = bool(t.get("refresh_token"))
            out["scope_before"] = t.get("scope")
            if t.get("refresh_token"):
                new = tiktok_cli.token_request({"grant_type": "refresh_token",
                                                "refresh_token": t["refresh_token"]})
                out["refresh_ok"] = True
                out["scope"] = new.get("scope")
                out["open_id"] = new.get("open_id")
            else:
                out["refresh_ok"] = False
        except SystemExit as e:
            out["refresh_ok"] = False
            out["error"] = str(e.code or "")
        except Exception as e:
            out["refresh_ok"] = False
            out["error"] = repr(e)[:300]
    else:
        out["refresh_ok"] = False
        out["error"] = "no token: neither tiktok_token.json nor the TIKTOK_TOKEN secret"
    t = tiktok_cli.load(TOKEN) or {}
    at = t.get("access_token")
    if at:
        try:
            r = requests.post(tiktok_cli.CREATOR_URL, timeout=30,
                              headers={"Authorization": "Bearer " + str(at),
                                       "Content-Type": "application/json; charset=UTF-8"})
            j = r.json()
            d = j.get("data") or {}
            out["creator_info"] = {"http": r.status_code,
                                   "error": (j.get("error") or {}).get("code"),
                                   "username": d.get("creator_username"),
                                   "privacy_level_options": d.get("privacy_level_options"),
                                   "max_video_post_duration_sec": d.get("max_video_post_duration_sec")}
        except Exception as e:
            out["creator_info"] = {"error": repr(e)[:200]}
        try:
            r = requests.get("https://open.tiktokapis.com/v2/user/info/?fields=display_name,username",
                             timeout=30, headers={"Authorization": "Bearer " + str(at)})
            out["user_info"] = (r.json().get("data") or {})
        except Exception as e:
            out["user_info"] = {"error": repr(e)[:200]}
    # اللي اتنشر فعلًا على الحساب (مش مسودات الإنبوكس): video/list بيرجع
    # البوستات اللي على البروفايل، عامة أو خاصة. صفر = مفيش حاجة اتنشرت.
    if at:
        try:
            r = requests.post(
                "https://open.tiktokapis.com/v2/video/list/"
                "?fields=id,title,create_time,share_url,duration",
                timeout=30, json={"max_count": 20},
                headers={"Authorization": "Bearer " + str(at),
                         "Content-Type": "application/json; charset=UTF-8"})
            j = r.json()
            vids = (j.get("data") or {}).get("videos") or []
            out["published_videos"] = {
                "http": r.status_code,
                "error": (j.get("error") or {}).get("code"),
                "count": len(vids),
                "sample": [{"id": v.get("id"),
                            "title": str(v.get("title") or "")[:60],
                            "create_time": v.get("create_time"),
                            "share_url": v.get("share_url")} for v in vids[:5]],
            }
        except Exception as e:
            out["published_videos"] = {"error": repr(e)[:200]}
    out["direct_post_possible"] = "video.publish" in str(out.get("scope") or "")
    # مقارنة بالفحص اللي قبله (الملف متسجل في الريبو) عشان نعرف نبّه لما
    # الصلاحية تتغيّر بس، مش كل يوم.
    prev_scope = ""
    try:
        with open(os.path.join(ROOT, "docs", "tiktok-status.json"), encoding="utf-8") as f:
            prev = json.load(f)
        prev_scope = str((prev or {}).get("scope") or "")
    except (OSError, ValueError):
        prev_scope = ""
    out["scope_previous"] = prev_scope
    out["scope_changed"] = bool(prev_scope) and prev_scope != str(out.get("scope") or "")
    try:
        os.makedirs(os.path.join(ROOT, "docs"), exist_ok=True)
        with open(os.path.join(ROOT, "docs", "tiktok-status.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    except OSError as e:
        say("كتابة docs/tiktok-status.json فشلت: %s" % e)
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0 if out.get("refresh_ok") else 1


AUTH_STATE = os.path.join(ROOT, "docs", "tiktok-auth-state.json")


def auth_link():
    """يبني لينك موافقة تيك توك بالـscope الكامل (فيه video.publish).

    مابيغيّرش أي حاجة: بيطبع اللينك ويسجّل الـstate عشان خطوة الكود تتأكد منه.
    """
    sys.path.insert(0, HERE)
    import tiktok_cli
    from urllib.parse import urlencode
    keys = keys()
    k = tiktok_cli.load(tiktok_cli.KEYS) or {}
    if not (k.get("client_key") and k.get("client_secret")):
        say("مفيش client_key/client_secret - مش قادرين نبني لينك الموافقة")
        result(stage="auth_link", ok=False, reason="no client credentials")
        return 1
    state = secrets.token_hex(16)
    url = tiktok_cli.AUTH_URL + "?" + urlencode({
        "client_key": k["client_key"], "scope": tiktok_cli.DIRECT_SCOPES,
        "response_type": "code", "redirect_uri": tiktok_cli.REDIRECT,
        "state": state})
    try:
        os.makedirs(os.path.dirname(AUTH_STATE), exist_ok=True)
        with open(AUTH_STATE, "w", encoding="utf-8") as f:
            json.dump({"state": state,
                       "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, f)
    except OSError as e:
        say("كتابة state فشلت: %s" % e)
        result(stage="auth_link", ok=False, reason="state write failed")
        return 1
    say("لينك الموافقة:")
    print(url, flush=True)
    result(stage="auth_link", ok=True, url=url, keys_ok=bool(keys))
    return 0


def auth_code(redirect_url):
    """يستبدل الكود اللي رجع من صفحة الموافقة بتوكن فيه video.publish."""
    sys.path.insert(0, HERE)
    import tiktok_cli
    from urllib.parse import parse_qs, urlparse
    q = parse_qs(urlparse(str(redirect_url or "")).query)
    if "error" in q:
        say("تيك توك رفض الموافقة: %s %s" % (q["error"][0],
                                             (q.get("error_description") or [""])[0]))
        result(stage="auth_code", ok=False, reason="consent refused: %s" % q["error"][0])
        return 1
    if "code" not in q:
        say("الرابط مفيهوش code - انسخ الرابط كامل من شريط العنوان")
        result(stage="auth_code", ok=False, reason="no code in the URL")
        return 1
    want = ""
    try:
        with open(AUTH_STATE, encoding="utf-8") as f:
            want = str((json.load(f) or {}).get("state") or "")
    except (OSError, ValueError):
        want = ""
    got = (q.get("state") or [""])[0]
    if want and got != want:
        say("الـstate مش مطابق - اللينك ده من محاولة قديمة")
        result(stage="auth_code", ok=False, reason="state mismatch")
        return 1
    if not keys():
        say("مفيش client credentials")
        result(stage="auth_code", ok=False, reason="no client credentials")
        return 1
    try:
        j = tiktok_cli.token_request({"grant_type": "authorization_code",
                                      "code": q["code"][0],
                                      "redirect_uri": tiktok_cli.REDIRECT})
    except SystemExit as e:
        result(stage="auth_code", ok=False, reason=str(e.code or "")[:300])
        return 1
    except Exception as e:
        result(stage="auth_code", ok=False, reason=repr(e)[:300])
        return 1
    scope = str(j.get("scope") or "")
    ok = "video.publish" in scope
    say("الصلاحيات بعد الربط: %s" % scope)
    result(stage="auth_code", ok=ok, scope=scope,
           has_publish="video.publish" in scope)
    return 0 if ok else 1


def summary():
    """يحفظ نتيجة الرفع في docs/tiktok-status.json عشان تتقرا من الريبو."""
    try:
        with open(RESULT, encoding="utf-8") as f:
            res = json.load(f)
    except (OSError, ValueError):
        res = {"ok": False, "reason": "no .tiktok_result.json"}
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "slot": os.environ.get("SLOT_DATE") or "",
           "run": os.environ.get("GITHUB_RUN_ID") or "",
           "caption": caption(),
           "result": res}
    path = os.path.join(ROOT, "docs", "tiktok-status.json")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
    except OSError as e:
        say("كتابة docs/tiktok-status.json فشلت: %s" % e)
        return 1
    print(json.dumps(rec, ensure_ascii=False, indent=2), flush=True)
    return 0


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
            say("تم: %s على TikTok %s (%s) %s" % (
                "نشر مباشر" if r.get("mode") == "direct" else "مسودة",
                r["publish_id"], r.get("status") or "؟",
                r.get("post_ids") or ""))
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
    # تيك توك موقوف بقرار المستخدم: أوامر النشر بترجع 0 بسطر واحد في السجل،
    # عشان مايبقاش فيه annotation أحمر ولا فشل للسلوت.
    if cmd in ("refresh", "publish", "post", "verdict", "summary"):
        if tiktok_pause.paused():
            return 0
    if cmd == "refresh":
        return refresh()
    if cmd == "publish":
        return publish(argv[2] if len(argv) > 2 else os.path.join(ROOT, "work", "final.mp4"))
    if cmd == "check":
        return check()
    if cmd == "auth-link":
        return auth_link()
    if cmd == "auth-code":
        return auth_code(argv[2] if len(argv) > 2 else "")
    if cmd == "summary":
        return summary()
    if cmd == "post":
        return post(argv[2] if len(argv) > 2 else os.path.join(ROOT, "work", "final.mp4"))
    if cmd == "verdict":
        return verdict()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
