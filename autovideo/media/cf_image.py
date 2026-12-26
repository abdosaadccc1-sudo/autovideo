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

# الحصة المجانية 10,000 neuron في اليوم لكل حساب، وLeonardo (flux-2-klein)
# بياكل ~2,100 في الصورة الواحدة: أربع صور والصبح خلص. flux-1-schnell بـ~43
# neuron للصورة 512×512 بأربع خطوات، يعني ~230 صورة في اليوم للحساب.
MODEL = "@cf/black-forest-labs/flux-1-schnell"

# موديلات JSON بس: مابتفهمش input_image، وأي multipart ليها = 400/6003.
JSON_ONLY_MODELS = {"@cf/black-forest-labs/flux-1-schnell"}

_said_ref_dropped = False


def _takes_image_input(model):
    """الموديل ده بياخد صورة مرجعية؟ (غير كده المرجع بيتشال وبيتسجل سطر)."""
    return str(model or "").strip() not in JSON_ONLY_MODELS

# تكلفة الـneuron: (لكل مربع 512×512، لكل خطوة). الأرقام من تسعير Cloudflare.
NEURON_COSTS = {
    "@cf/black-forest-labs/flux-1-schnell": (4.8, 9.6),
    "@cf/black-forest-labs/flux-2-klein-4b": (530.0, 11.0),
}
NEURON_DEFAULT = (530.0, 11.0)   # نموذج مش معروف = نحسبه غالي، مش رخيص

DEFAULT_SIZE = 512      # بنولّد صغير ونكبّر بعدين: نفس الصورة بربع التكلفة
DEFAULT_STEPS = 4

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
# عدادات التشغيل: كل صورة بتكلّف كام، والتشغيل كله، وكل توكن عمل إيه
_stats = {"images": 0, "neurons": 0.0, "tokens": {}}


def pool(cfg):
    # توكن مخصص لـWorkers AI لوحده (cf_ai_token): لو موجود بيبقى هو الوحيد
    # اللي بيتجرّب، عشان توكن النشر اللي مالوش صلاحية AI مايسقّطش الصور.
    t = str(cfg.get("cf_ai_token") or "").strip()
    a = str(cfg.get("cf_account") or "").strip()
    if t and a:
        return [(t, a)]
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
    """يرجّع حالة التوكنات والعدادات لأولها (للاختبارات ولبداية تشغيل جديد)."""
    global _off
    with _lock:
        _dead.clear()
        _fails.clear()
        _state["last"] = 0.0
        _state["rr"] = 0
        _stats["images"] = 0
        _stats["neurons"] = 0.0
        _stats["tokens"] = {}
        _off = False


def stats():
    """عدّادات التشغيل الحالي: صور، neurons مقدّرة، ولكل توكن."""
    with _lock:
        return {"images": _stats["images"],
                "neurons": round(_stats["neurons"], 1),
                "tokens": {k: dict(v) for k, v in _stats["tokens"].items()}}


def _token_stats(i):
    with _lock:
        return _stats["tokens"].setdefault(i, {"requests": 0, "ok": 0, "429": 0})


def model_for(cfg):
    """اسم الموديل من الإعدادات (cf_image_model)، وإلا الافتراضي الرخيص."""
    cfg = cfg or {}
    return str(cfg.get("cf_image_model") or MODEL).strip() or MODEL


def _size_and_steps(cfg):
    """(المقاس، الخطوات) من الإعدادات بحدود آمنة: 256-1024 و1-8."""
    cfg = cfg or {}
    try:
        size = int(cfg.get("cf_image_size") or DEFAULT_SIZE)
    except (TypeError, ValueError):
        size = DEFAULT_SIZE
    size = max(256, min(1024, size))
    try:
        steps = int(cfg.get("cf_image_steps") or DEFAULT_STEPS)
    except (TypeError, ValueError):
        steps = DEFAULT_STEPS
    return size, max(1, min(8, steps))


def estimate_neurons(model, width, height, steps):
    """تكلفة الصورة بالـneuron: مربعات 512×512 + خطوات."""
    per_tile, per_step = NEURON_COSTS.get(model, NEURON_DEFAULT)
    tiles = max(1, -(-int(width) // 512)) * max(1, -(-int(height) // 512))
    return round(tiles * per_tile + max(1, int(steps)) * per_step, 1)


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
        if "429" in str(why):
            _stats["tokens"].setdefault(i, {"requests": 0, "ok": 0, "429": 0})["429"] += 1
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


def _ffmpeg_fit(raw, path, vw, vh):
    """يكبّر/يقص الصورة على مقاس الفيديو بالظبط بـffmpeg."""
    import subprocess
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", raw,
           "-vf", ("scale=%d:%d:force_original_aspect_ratio=increase,"
                   "crop=%d:%d" % (vw, vh, vw, vh)),
           "-frames:v", "1", "-q:v", "2", path]
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120)
    return os.path.exists(path) and os.path.getsize(path) > 5000


def _pil_fit(raw, path, vw, vh):
    """نفس العملية بـPIL لو ffmpeg مش موجود."""
    from PIL import Image
    with Image.open(raw) as im:
        im = im.convert("RGB")
        w, h = im.size
        th = int(w * vh / vw)
        if h > th:
            top = (h - th) // 2
            im = im.crop((0, top, w, top + th))
        im.resize((vw, vh)).save(path, format="JPEG", quality=92)
    return os.path.exists(path) and os.path.getsize(path) > 5000


def _save(img_bytes, path, vw, vh, log=print):
    """يحفظ الصورة الصغيرة، وبعدين يكبّرها على مقاس الفيديو (ffmpeg، وPIL بديل)."""
    raw = path + ".raw.jpg"
    with open(raw, "wb") as f:
        f.write(img_bytes)
    ok = False
    try:
        ok = _ffmpeg_fit(raw, path, vw, vh)
    except Exception as e:
        log("CF upscale with ffmpeg failed (%s) - using PIL" % (repr(e)[:80],))
        ok = False
    if not ok:
        try:
            ok = _pil_fit(raw, path, vw, vh)
        except Exception as e:
            log("CF upscale with PIL failed too: %r" % (e,))
            ok = False
    try:
        os.remove(raw)
    except OSError:
        pass
    if not ok:
        try:
            os.remove(path)
        except OSError:
            pass
    return ok


def generate(prompt, path, vw, vh, cfg, ref_path=None, log=print):
    global _said_ref_dropped
    creds = pool(cfg)
    if not creds:
        return False
    if _off:
        log("CF skipped: all tokens retired this run")
        return False
    ref = _ref_bytes(ref_path) if ref_path and os.path.isfile(ref_path) else None
    model = model_for(cfg)
    size, steps = _size_and_steps(cfg)
    cost = estimate_neurons(model, size, size, steps)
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
        _token_stats(i)["requests"] += 1
        url = ("https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s"
               % (acc, model))
        # التوليد صغير ورخيص، والتكبير على مقاس الفيديو بيحصل بعد كده
        # flux-1-schnell بياخد JSON بس: multipart بيرجع 400/6003 "Request body
        # is not valid json"، وwidth/height مش في مخططه أصلاً (prompt وsteps بس،
        # والتكبير على مقاس الفيديو بيحصل بعد كده). الصورة المرجعية لوحدها محتاجة
        # multipart لأنها bytes.
        body = {"prompt": str(prompt)[:2000], "steps": steps}
        multipart = None
        ref_here = ref if _takes_image_input(model) else None
        if ref and ref_here is None and not _said_ref_dropped:
            # الموديل ده JSON بس: الصورة المرجعية بتخلي الطلب multipart و
            # Cloudflare بيرفضه 400/6003 «Request body is not valid json»،
            # فبنبعت JSON وبنسيب المرجع. السطر ده عشان اللي بعده يعرف إن
            # مرجع الستايل مش بيتطبق على الموديل ده.
            _said_ref_dropped = True
            log("CF image: reference image dropped - %s takes JSON only, so the "
                "style reference is not applied" % model)
        if ref_here:
            multipart = {"prompt": (None, body["prompt"]),
                         "width": (None, str(size)), "height": (None, str(size)),
                         "steps": (None, str(steps)),
                         "input_image_0": ("owl_reference.jpg", ref_here, "image/jpeg")}
        try:
            if multipart is None:
                r = requests.post(
                    url,
                    headers={"Authorization": "Bearer " + tok,
                             "Content-Type": "application/json"},
                    json=body, timeout=(15, 120))
            else:
                r = requests.post(url, headers={"Authorization": "Bearer " + tok},
                                  files=multipart, timeout=(15, 120))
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
                    saved = _save(img, path, vw, vh, log=log)
                except Exception as e:
                    log("CF image decode failed: %r" % (e,))
                    return False
                if saved:
                    with _lock:
                        _stats["images"] += 1
                        _stats["neurons"] += cost
                        _stats["tokens"].setdefault(
                            i, {"requests": 0, "ok": 0, "429": 0})["ok"] += 1
                        total, images = _stats["neurons"], _stats["images"]
                    log("CF image: %s %dx%d %d steps, ~%s neurons this image, "
                        "~%s neurons this run (%d images), token %d/%d"
                        % (model, size, size, steps, cost, round(total, 1),
                           images, i + 1, len(creds)))
                return saved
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
