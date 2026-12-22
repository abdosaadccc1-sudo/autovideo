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
MAX_TOTAL = 600        # أقصى وقت لصورة واحدة
MAX_ATTEMPTS = 8

_lock = threading.Lock()
_cooldown = {}         # index التوكن -> وقت الجاهزية
_fails = {}            # index التوكن -> عدد 429 متتالية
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


def _pick(n):
    """يرجع (index, ثواني انتظار). يفضّل أي توكن جاهز بالتناوب."""
    now = time.time()
    with _lock:
        for k in range(n):
            i = (_state["rr"] + k) % n
            if _cooldown.get(i, 0) <= now:
                _state["rr"] = i + 1
                return i, 0.0
        i = min(range(n), key=lambda x: _cooldown.get(x, 0))
        return i, max(0.0, _cooldown[i] - now)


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
    ref = _ref_bytes(ref_path) if ref_path and os.path.isfile(ref_path) else None
    t_end = time.time() + MAX_TOTAL
    transient = 0

    for attempt in range(1, MAX_ATTEMPTS + 1):
        if time.time() > t_end:
            break
        i, wait = _pick(len(creds))
        if wait > 0:
            time.sleep(min(wait, 120))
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
            try:
                ra = float(r.headers.get("Retry-After", ""))
            except ValueError:
                ra = min(30 * 2 ** (_fails[i] - 1), 900)
            with _lock:
                _cooldown[i] = time.time() + ra
            log("CF 429 on token %d, cooldown %ds" % (i + 1, ra))
        elif code in (401, 403):
            with _lock:
                _cooldown[i] = time.time() + 3600
            log("CF auth error %d on token %d, resting it 1h" % (code, i + 1))
        elif code >= 500 or code == 408:
            transient += 1
            log("CF server error %d, retry %d" % (code, attempt))
            time.sleep(min(5 * 2 ** (transient - 1), 60) + random.random())
        else:   # 400/422...: المشكلة في الطلب نفسه، إعادة نفس البرومبت مالهاش لازمة
            log("CF rejected request %d: %s" % (code, r.text[:120].replace("\n", " ")))
            return False
    log("CF image gave up after retries")
    return False
