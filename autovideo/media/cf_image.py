"""توليد صور Cloudflare FLUX.2 Klein.

منقول حرفياً من cf_image.py القديم: تدوير توكنات، مباعدة بين الطلبات،
backoff ذكي (Retry-After لـ 429)، وتمييز الأخطاء المؤقتة من الدائمة.
التوكنات بتتقرا من config.json: cf_pool أو cf_token/cf_account."""
import os
import time
import base64
import random
import threading
from io import BytesIO

import requests

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
MIN_GAP = 1.5          # ثواني بين أي طلبين (بين كل الـ threads)
MAX_TOTAL = 120        # أقصى وقت لصورة واحدة (كان 600 وبيهدر الدقايق)
MAX_ATTEMPTS = 4

# سياسة التوكنات: أي 429 أو خطأ صلاحية بيعتزل التوكن للتشغيل كله، ومافيش أي
# انتظار. السبب: الـ429 في Cloudflare معناه إن حصة الحساب خلصت (Neurons) أو
# إن الليميت اتمسك، ووقتها الاستنى مش هيفيد: كان الكود بينام لحد 900 ثانية
# لكل توكن، وبعدين المشهد يستنى 120 ثانية × 8 محاولات، فالمشهد الواحد كان
# ياخد ربع ساعة والتشغيل كله 56 دقيقة. بدل كده: التوكن يتشال فورًا، والمشهد
# يروح للمزود اللي بعده (Pollinations) من غير ثانية انتظار.
_lock = threading.Lock()
_dead = {}             # index التوكن -> وقت إهماله في التشغيل الحالي
_off = False           # كل التوكنات اتشالت: CF مقفول لباقي التشغيل
_fails = {}            # index التوكن -> عدد 429 متتالية (للسجل بس)
_state = {"last": 0.0, "rr": 0}


def pool(cfg):
    out = []
    for e in cfg.get("cf_pool") or []:
        t = str(e.get("token") or "").strip()
        a = str(e.get("account") or "").strip()
        if t and a and (t, a) not in out:
            out.append((t, a))
    t = str(cfg.get("cf_token") or "").strip()
    a = str(cfg.get("cf_account") or "").strip()
    if t and a and (t, a) not in out:
        out.append((t, a))
    return out


def reset():
    """يرجّع حالة التوكنات لأولها (للاختبارات ولبداية تشغيل جديد)."""
    global _off
    with _lock:
        _dead.clear()
        _fails.clear()
        _state["last"] = 0.0
        _state["rr"] = 0
        _off = False


def off():
    """هل CF اتقفل للتشغيل الحالي؟"""
    return _off


def _pick(n):
    """index توكن حي، أو None لو كل التوكنات اتشالت. ما بينتظرش أبدًا."""
    with _lock:
        for k in range(n):
            i = (_state["rr"] + k) % n
            if i not in _dead:
                _state["rr"] = i + 1
                return i
    return None


def _retire(i, why, n, log=print):
    """يعتزل التوكن للتشغيل كله من غير أي انتظار."""
    global _off
    with _lock:
        _dead[i] = time.time()
        last = all(x in _dead for x in range(n))
        if last:
            _off = True
    log("CF token %d retired for this run (%s)%s"
        % (i + 1, why,
           " - all tokens gone, next provider takes over" if last else ""))


def _throttle():
    with _lock:
        now = time.time()
        wait = max(0.0, _state["last"] + MIN_GAP - now)
        _state["last"] = now + wait
    if wait:
        time.sleep(wait)


def _decode(r):
    if r.headers.get("content-type", "").startswith("image/"):
        return r.content
    try:
        data = r.json() or {}
        enc = (data.get("result") or {}).get("image") or data.get("image")
        return base64.b64decode(enc) if enc else None
    except Exception:
        return None


def _ref_bytes(ref_path):
    from PIL import Image
    with Image.open(ref_path) as im:
        im = im.convert("RGB")
        im.thumbnail((511, 511), Image.Resampling.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="JPEG", quality=90)
        return buf.getvalue()


def _save(img_bytes, path, vw, vh):
    from PIL import Image
    im = Image.open(BytesIO(img_bytes)).convert("RGB")
    w, h = im.size
    th = int(w * vh / vw)
    if h > th:
        top = (h - th) // 2
        im = im.crop((0, top, w, top + th))
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        im.resize((vw, vh)).save(f, format="JPEG", quality=92)
    if os.path.getsize(tmp) <= 5000:
        os.remove(tmp)
        return False
    os.replace(tmp, path)
    return True


def generate(prompt, path, vw, vh, cfg, ref_path=None, log=print):
    creds = pool(cfg)
    if not creds:
        return False
    if _off:
        log("CF skipped: all tokens retired this run")
        return False
    ref = _ref_bytes(ref_path) if ref_path and os.path.isfile(ref_path) else None
    t_end = time.time() + MAX_TOTAL
    transient = 0

    for attempt in range(1, MAX_ATTEMPTS + 1):
        if time.time() > t_end:
            break
        i = _pick(len(creds))
        if i is None:
            log("CF: no usable token left, handing over to the next provider")
            return False
        _throttle()
        tok, acc = creds[i]
        url = ("https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s"
               % (acc, MODEL))
        fields = {"prompt": (None, str(prompt)[:2000]),
                  "width": (None, str(vw)), "height": (None, str(vh))}
        if ref:
            fields["input_image_0"] = ("owl_reference.jpg", ref, "image/jpeg")
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + tok},
                              files=fields, timeout=(15, 120))
        except requests.RequestException as e:
            transient += 1
            log("CF network error (%s), retry %d" % (type(e).__name__, attempt))
            time.sleep(min(5 * 2 ** (transient - 1), 60) + random.random())
            continue

        if r.ok:
            img = _decode(r)
            if img:
                _fails[i] = 0
                try:
                    return _save(img, path, vw, vh)
                except Exception as e:
                    log("CF image decode failed: %r" % (e,))
                    return False
            transient += 1          # 200 من غير صورة: غالبا ضغط مؤقت
            time.sleep(5 * transient)
            continue

        code = r.status_code
        if code == 429:
            _fails[i] = _fails.get(i, 0) + 1
            # من غير أي انتظار: التوكن بيتشال والمحاولة اللي بعدها على توكن تاني
            _retire(i, "429", len(creds), log)
            continue
        elif code in (401, 403):
            _retire(i, "auth %d" % code, len(creds), log)
            continue
        elif code >= 500 or code == 408:
            transient += 1
            log("CF server error %d, retry %d" % (code, attempt))
            time.sleep(min(5 * 2 ** (transient - 1), 60) + random.random())
        else:   # 400/422...: المشكلة في الطلب نفسه، إعادة نفس البرومبت مالهاش لازمة
            log("CF rejected request %d: %s" % (code, r.text[:120].replace("\n", " ")))
            return False
    log("CF image gave up after retries")
    return False
