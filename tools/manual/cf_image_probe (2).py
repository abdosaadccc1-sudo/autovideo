"""فحص توكن كلاودفلير: صورة واحدة من Workers AI.

بيقرا cf_token/cf_account (أو cf_pool) من config.json بنفس منطق
autovideo/media/cf_image.py، وبيدّي لكل توكن سطر واحد: التوكن سليم؟،
التوكن شايف أنهي حسابات؟، والصورة طلعت ولا لأ. القيمة نفسها (التوكن)
مابتتطبعش - الطول بس، ومعرّفات الحسابات مش سرّية.

لو الحساب المضبوط في الإعدادات مش من حسابات التوكن، الفحص بيجرّب حساب
التوكن نفسه ويقول أنهي حساب اشتغل - عشان نعرف نظبّط cf_account صح.

الاستخدام: python tools/manual/cf_image_probe.py  (كود الخروج 0 = صورة فعلًا)
"""
import base64
import json
import os
import sys
import time

import requests

# السكربت بيتشغل من جذر الريبو، فـsys.path فيه tools/manual مش الجذر:
# من غيره autovideo مش بتتلاقى (ModuleNotFoundError في Actions).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from autovideo.media import cf_image  # noqa: E402

PROMPT = ("Cinematic wide shot of the Great Pyramid of Giza at golden hour, "
          "dramatic lighting, photorealistic, no text")
API = "https://api.cloudflare.com/client/v4"
URL = API + "/accounts/%s/ai/run/%s"
VERIFY = API + "/user/tokens/verify"
ACCOUNTS = API + "/accounts"


def _json(resp):
    if "json" in resp.headers.get("content-type", ""):
        return resp.json() or {}
    return {}


def _head(token):
    return {"Authorization": "Bearer " + token}


def _image(token, account, model):
    """(نجح؟، رسالة قصيرة)."""
    started = time.time()
    try:
        r = requests.post(URL % (account, model), headers=_head(token),
                          json={"prompt": PROMPT, "steps": 4}, timeout=120)
    except Exception as e:
        return False, "EXCEPTION %s" % type(e).__name__
    took = time.time() - started
    body = _json(r)
    image = (body.get("result") or {}).get("image")
    if r.ok and image:
        return True, "OK http %s, %d bytes, %.0fs" % (
            r.status_code, len(base64.b64decode(image)), took)
    return False, "FAIL http %s, %.0fs, errors=%s" % (
        r.status_code, took, body.get("errors") or r.text[:160])


def main():
    with open("config.json", encoding="utf-8") as f:
        cfg = json.load(f)
    pairs = cf_image.pool(cfg)
    model = cf_image.model_for(cfg)
    print("tokens in pool: %d, model: %s" % (len(pairs), model))
    if not pairs:
        print("NO TOKEN: cf_token and cf_account must both be set")
        return 1
    ok = 0
    for i, (token, account) in enumerate(pairs):
        print("token %d: length %d, configured account %s"
              % (i, len(token), account))
        try:
            v = requests.get(VERIFY, headers=_head(token), timeout=60)
            print("  verify: http %s result=%s errors=%s"
                  % (v.status_code, _json(v).get("result"), _json(v).get("errors")))
        except Exception as e:
            print("  verify: EXCEPTION %s" % type(e).__name__)
        seen = []
        try:
            a = requests.get(ACCOUNTS, headers=_head(token), timeout=60)
            body = _json(a)
            seen = [x.get("id") for x in (body.get("result") or []) if x.get("id")]
            print("  accounts: http %s ids=%s errors=%s"
                  % (a.status_code, seen[:5], body.get("errors")))
        except Exception as e:
            print("  accounts: EXCEPTION %s" % type(e).__name__)
        candidates = [account] + [x for x in seen if x != account]
        for cand in candidates:
            worked, note = _image(token, cand, model)
            print("token %d: %s with account %s" % (i, note, cand))
            if worked:
                ok += 1
                break
    print("RESULT: %d/%d tokens returned an image" % (ok, len(pairs)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
