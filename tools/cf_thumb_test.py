#!/usr/bin/env python3
"""
cf_thumb_test.py: تجربة صورة الغلاف بموديل FLUX.2 klein من Cloudflare، من غير ما تلمس auto_video.py.

  python cf_thumb_test.py                    # موديل 4B مع صورة البومة المرجعية
  python cf_thumb_test.py --model 9b         # نفس التجربة بـ9B للمقارنة (أغلى حوالي 12 ضعف في الحصة)
  python cf_thumb_test.py --noref            # من غير صورة البومة
  python cf_thumb_test.py --topic "Roman self healing concrete"

بيحفظ الصورة في التحميلات: thumb_test_4b.jpg (أو 9b). مش بيطبع التوكن أبداً.
"""
import argparse
import base64
import json
import os
import sys
import time
from io import BytesIO

import requests

HOME = os.path.expanduser("~/autovideo")
MODELS = {"4b": "@cf/black-forest-labs/flux-2-klein-4b",
          "9b": "@cf/black-forest-labs/flux-2-klein-9b"}
BASE = os.environ.get("CF_BASE", "https://api.cloudflare.com")
TOK_KEYS = ("cf_token", "cloudflare_token", "cf_api_token", "cloudflare_api_token")
ACC_KEYS = ("cf_account", "cf_account_id", "cloudflare_account_id", "cloudflare_account")

ap = argparse.ArgumentParser()
ap.add_argument("--model", choices=sorted(MODELS), default="4b")
ap.add_argument("--topic", default="Roman self-healing concrete")
ap.add_argument("--noref", action="store_true")
ap.add_argument("--out", default=None)
ap.add_argument("--timeout", type=int, default=90, help="أقصى انتظار بالثواني")
ap.add_argument("--refname", default="input_image_0", help="اسم حقل الصورة المرجعية")
ap.add_argument("--png", action="store_true", help="ابعت المرجع PNG بدل JPEG")
ap.add_argument("--refsize", type=int, default=512, help="حجم المرجع (مربع)")
a = ap.parse_args()

try:
    cfg = json.load(open(os.path.join(HOME, "config.json"), encoding="utf-8"))
except Exception as e:
    sys.exit("❌ مش قادر أقرأ config.json: %r" % (e,))


def first(keys):
    for k in keys:
        v = cfg.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


tok, acc = first(TOK_KEYS), first(ACC_KEYS)
if not tok or not acc:
    names = sorted(k for k in cfg if "cf" in k.lower() or "cloudflare" in k.lower())
    sys.exit("❌ مش لاقي توكن أو حساب Cloudflare في config.json.\n"
             "   المفاتيح اللي فيها cf أو cloudflare (الأسماء بس): %s\n"
             "   ابعتلي الأسماء دي وأظبط السكريبت." % (names or "مفيش"))

ref_path = os.path.join(HOME, "assets", "owl_reference.jpg")
ref = None
if not a.noref and os.path.exists(ref_path):
    from PIL import Image, ImageOps
    with Image.open(ref_path) as im:
        buf = BytesIO()
        small = ImageOps.fit(im.convert("RGB"), (a.refsize, a.refsize))
        if a.png:
            small.save(buf, "PNG")
        else:
            small.save(buf, "JPEG", quality=92)
        ref = buf.getvalue()
elif not a.noref:
    print("⚠️ assets/owl_reference.jpg مش موجودة، هكمّل من غير صورة مرجعية")

prompt = (
    "Create an exceptionally professional, colorful, cinematic "
    "16:9 YouTube thumbnail about: " + a.topic + ". "
    + ("Use the uploaded owl image as the exact character identity reference. "
       "Preserve the owl's recognizable original face, eyes, beak, "
       "feather colors and distinctive features. Do not redesign its face. "
       "Make this owl a large prominent main character, clearly visible "
       "from the waist up or full body, naturally integrated into the scene. "
       "Dress the owl in a beautiful topic-appropriate outfit. " if ref else "")
    + "Show the topic's most striking visual environment behind it. "
    "Bright vivid cinematic colors, beautiful dramatic lighting, "
    "premium polished movie-poster quality, strong depth and contrast. "
    "Keep some clean negative space on one side for later Arabic title. "
    "Wide horizontal 1280x720 composition. "
    "Absolutely no text, letters, captions, logos or watermark."
)

fields = {"prompt": (None, prompt), "width": (None, "1280"), "height": (None, "720")}
if ref:
    fields[a.refname] = (("owl.png", ref, "image/png") if a.png else ("owl.jpg", ref, "image/jpeg"))

url = "%s/client/v4/accounts/%s/ai/run/%s" % (BASE, acc, MODELS[a.model])
print("موديل:", MODELS[a.model], "| مرجع:", ("%s %s %dpx" % (a.refname, "PNG" if a.png else "JPEG", a.refsize)) if ref else "لا",
      "| بيولّد (أقصى %d ثانية)..." % a.timeout, flush=True)
t0 = time.time()
try:
    r = requests.post(url, headers={"Authorization": "Bearer " + tok}, files=fields, timeout=a.timeout)
except requests.exceptions.Timeout:
    sys.exit("⏱️ مفيش رد من Cloudflare بعد %d ثانية (الطلب اتعلّق). جرّب خيار تاني." % a.timeout)
except Exception as e:
    sys.exit("❌ فشل الاتصال: %r" % (str(e)[:150],))
dt = time.time() - t0

raw = None
if r.ok:
    if r.headers.get("content-type", "").startswith("image/"):
        raw = r.content
    else:
        try:
            j = r.json()
            b64 = (j.get("result") or {}).get("image") or j.get("image")
            raw = base64.b64decode(b64) if b64 else None
        except Exception:
            raw = None
if not raw:
    hint = {429: "حصة Cloudflare اليومية خلصت (بتتجدد 2 الفجر بتوقيتك)",
            401: "التوكن غلط أو منتهي", 403: "التوكن ملوش صلاحية Workers AI",
            400: "Cloudflare رفض شكل الطلب (قول لي الرسالة اللي تحت)"}.get(r.status_code, "")
    sys.exit("❌ HTTP %d %s\n   %s" % (r.status_code, hint, r.text[:300].replace(acc, "<account>")))

from PIL import Image
im = Image.open(BytesIO(raw)).convert("RGB")
out = a.out or ("/sdcard/Download/thumb_test_%s.jpg" % a.model
                if os.path.isdir("/sdcard/Download")
                else os.path.expanduser("~/thumb_test_%s.jpg" % a.model))
im.save(out, "JPEG", quality=92)
print("✅ اتولّدت في %.0f ثانية، الحجم %dx%d" % (dt, im.size[0], im.size[1]))
print("   اتحفظت في:", out)
