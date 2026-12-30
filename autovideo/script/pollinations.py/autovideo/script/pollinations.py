"""Pollinations: توليد صورة من نص، من غير مفتاح ولا حساب.

موديول مستقل: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا من النشر.
`images.py` عنده مسار Pollinations بتاعه (بديل عند فشل Cloudflare)، وده مش
بديل عنه ولا بيغيّره — ده مدخل مستقل للاختبار والاستخدام اليدوي.

- المصدر: https://image.pollinations.ai/prompt/<prompt> — من غير مفتاح.
  لو `POLLINATIONS_TOKEN` موجود بيتبعت كـBearer (حد أعلى للمعدل).
- المجاني بيتظبط على الـIP: صورة كل ~45 ثانية، وبعدها 402. هنا مفيش انتظار:
  402/429 = False وسطر لوج واحد بالثواني اللي الطلب طلبها، والمتصل هو اللي
  يقرر يستنى ولا لأ.
- الفشل مقفول: أي خطأ (شبكة، رد مش 200، مش صورة، ملف صغير) = False وسطر
  لوج واحد. مفيش استثناء بيطلع، ومفيش ملف نصف مكتوب (بنكتب على `.part`
  وبعدين `os.replace`).
- الرد لازم يكون صورة فعلية: `content-type` بيبدأ بـ`image/` والحجم فوق
  `MIN_BYTES`. صفحة HTML بترجع 200 مش صورة.

الاستخدام من الطرفية:
    python -m autovideo.script.pollinations --prompt "mosque at night" --out /tmp/x.jpg
"""
import json
import os
import sys
import urllib.parse

import requests

BASE = "https://image.pollinations.ai/prompt/%s"
SOURCE = "pollinations"
TIMEOUT = 60
MIN_BYTES = 1024
DEFAULT_MODEL = "flux"


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def _http(http=None):
    return http if http is not None else requests


def _headers():
    token = (os.environ.get("POLLINATIONS_TOKEN") or "").strip()
    return {"Authorization": "Bearer %s" % token} if token else {}


def url_for(prompt, width=1080, height=1920, seed=None, model=None, nologo=True):
    """رابط التوليد. البرومبت بيتشفّر في المسار، والباقي في الـquery."""
    text = urllib.parse.quote(str(prompt or "").strip(), safe="")
    params = {"width": int(width), "height": int(height)}
    if seed is not None:
        params["seed"] = int(seed)
    if model:
        params["model"] = str(model)
    if nologo:
        params["nologo"] = "true"
    return BASE % text + "?" + urllib.parse.urlencode(params)


def _wait_seconds(response, default=45):
    """الثواني اللي الطلب طلبها قبل المحاولة الجاية، وإلا الافتراضي."""
    headers = getattr(response, "headers", None) or {}
    for name in ("retry-after", "x-ratelimit-reset", "x-ratelimit-reset-requests"):
        raw = headers.get(name) if hasattr(headers, "get") else None
        if raw in (None, ""):
            continue
        try:
            return max(1, int(float(str(raw).strip())))
        except (TypeError, ValueError):
            continue
    return default


def _is_image(response):
    headers = getattr(response, "headers", None) or {}
    kind = str(headers.get("content-type") if hasattr(headers, "get") else "" or "")
    return kind.strip().lower().startswith("image/")


def generate(prompt, out_path, width=1080, height=1920, seed=None, model=None,
             timeout=TIMEOUT, http=None, log=print):
    """صورة واحدة على `out_path`. True لو اتكتبت، False لو فشلت.

    مفيش انتظار ولا إعادة محاولة هنا: 402 معناها الحد خلص، والمتصل يقرر.
    """
    text = str(prompt or "").strip()
    if not text:
        _say(log, "POLLINATIONS: برومبت فاضي")
        return False
    if not out_path:
        _say(log, "POLLINATIONS: مفيش مسار")
        return False
    url = url_for(text, width=width, height=height, seed=seed, model=model)
    try:
        response = _http(http).get(url, headers=_headers(), timeout=timeout)
    except Exception as e:
        _say(log, "POLLINATIONS: الشبكة فشلت - %r" % (e,))
        return False

    status = getattr(response, "status_code", 0)
    if status in (402, 429):
        _say(log, "POLLINATIONS: الحد خلص (رد %s) - استنى %ds"
             % (status, _wait_seconds(response)))
        return False
    if status != 200:
        _say(log, "POLLINATIONS: رد %s" % (status,))
        return False
    if not _is_image(response):
        _say(log, "POLLINATIONS: الرد مش صورة")
        return False

    body = getattr(response, "content", None)
    if not isinstance(body, (bytes, bytearray)) or len(body) < MIN_BYTES:
        _say(log, "POLLINATIONS: الصورة فاضية أو أصغر من %d بايت" % MIN_BYTES)
        return False

    tmp = str(out_path) + ".part"
    try:
        folder = os.path.dirname(os.path.abspath(str(out_path)))
        if folder and not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        with open(tmp, "wb") as fh:
            fh.write(bytes(body))
        os.replace(tmp, str(out_path))
    except Exception as e:
        _say(log, "POLLINATIONS: الكتابة فشلت - %r" % (e,))
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False
    _say(log, "POLLINATIONS: %d بايت -> %s" % (len(body), out_path))
    return True


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="توليد صورة من Pollinations")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    args = parser.parse_args(argv)
    ok = generate(args.prompt, args.out, width=args.width, height=args.height,
                  seed=args.seed, model=args.model)
    print(json.dumps({"ok": ok, "out": args.out, "url": url_for(
        args.prompt, width=args.width, height=args.height,
        seed=args.seed, model=args.model)}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
