import base64, json, os, time, urllib.parse
import requests
os.chdir(os.path.expanduser("~/autovideo"))
c = json.load(open("config.json", encoding="utf-8"))
out = os.path.expanduser("~/storage/downloads")
P = "Cinematic wide shot of the Great Pyramid of Giza at golden hour, dramatic lighting, high contrast, photorealistic, no text"
print("— Cloudflare (Workers AI) —")
tok, acc = (c.get("cf_token") or "").strip(), (c.get("cf_account") or "").strip()
if not tok or not acc:
    print("❌ المفتاح أو رقم الحساب مش مضبوط في config.json")
else:
    t = time.time()
    try:
        r = requests.post("https://api.cloudflare.com/client/v4/accounts/%s/ai/run/@cf/black-forest-labs/flux-1-schnell" % acc,
                          headers={"Authorization": "Bearer " + tok}, json={"prompt": P, "steps": 4}, timeout=120)
        j = r.json() if "json" in r.headers.get("content-type", "") else {}
        img = (j.get("result") or {}).get("image")
        if r.ok and img:
            open(os.path.join(out, "test_cloudflare.jpg"), "wb").write(base64.b64decode(img))
            print("✅ شغال، %.0f ثانية — الصورة: التنزيلات/test_cloudflare.jpg" % (time.time() - t))
        else:
            print("❌ HTTP", r.status_code, str(j.get("errors") or r.text[:150])[:200])
    except Exception as e:
        print("❌", type(e).__name__)
print("— Pollinations (المستخدم فعليًا في الكود) —")
t = time.time()
try:
    r = requests.get("https://image.pollinations.ai/prompt/%s?width=1280&height=720&model=flux&nologo=true" % urllib.parse.quote(P), timeout=180)
    if r.ok and len(r.content) > 5000:
        open(os.path.join(out, "test_pollinations.jpg"), "wb").write(r.content)
        print("✅ شغال، %.0f ثانية — الصورة: التنزيلات/test_pollinations.jpg" % (time.time() - t))
    else:
        print("❌ HTTP", r.status_code, r.text[:100])
except Exception as e:
    print("❌", type(e).__name__)
