"""فحص توكن كلاودفلير: صورة واحدة من Workers AI.

بيقرا cf_token/cf_account (أو cf_pool) من config.json بنفس منطق
autovideo/media/cf_image.py، وبيدّي لكل توكن سطر واحد: نجح ولا لأ، حجم
الصورة، والوقت. القيمة نفسها (التوكن) مابتتطبعش ولا بتتسجل في أي مكان.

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
URL = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s"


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
        started = time.time()
        try:
            r = requests.post(URL % (account, model),
                              headers={"Authorization": "Bearer " + token},
                              json={"prompt": PROMPT, "steps": 4}, timeout=120)
        except Exception as e:
            print("token %d: EXCEPTION %s" % (i, type(e).__name__))
            continue
        took = time.time() - started
        body = r.json() if "json" in r.headers.get("content-type", "") else {}
        image = (body.get("result") or {}).get("image")
        if r.ok and image:
            ok += 1
            size = len(base64.b64decode(image))
            print("token %d: OK http %s, %d bytes, %.0fs"
                  % (i, r.status_code, size, took))
        else:
            print("token %d: FAIL http %s, %.0fs, errors=%s"
                  % (i, r.status_code, took, body.get("errors") or r.text[:200]))
    print("RESULT: %d/%d tokens returned an image" % (ok, len(pairs)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
