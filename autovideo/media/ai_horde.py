"""Optional AI Horde image provider.

Disabled unless ai_horde_enabled is explicitly true. Uses existing
requests/Pillow dependencies and never publishes media.
"""
import base64, binascii, os, time
import requests

API_BASE = "https://aihorde.net/api/v2"
CLIENT_AGENT = "AutoVideo/optional-ai-horde-provider"
SUBMIT_TIMEOUT = 20
POLL_TIMEOUT = 15
MAX_WAIT = 120
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def _enabled(cfg):
    return bool((cfg or {}).get("ai_horde_enabled") is True)


def _headers(cfg):
    key = str((cfg or {}).get("ai_horde_api_key") or os.environ.get("AI_HORDE_API_KEY") or "0000000000").strip()
    return {"apikey": key, "Client-Agent": CLIENT_AGENT, "Accept": "application/json"}


def _decode_image(value):
    if not isinstance(value, str) or not value:
        return None
    # Never fetch arbitrary worker URLs: only accept base64 image payloads.
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return None
    return raw if raw and len(raw) <= MAX_IMAGE_BYTES else None


def _save_image(raw, path, width, height):
    from io import BytesIO
    from PIL import Image, ImageOps

    with Image.open(BytesIO(raw)) as source:
        source.verify()
    with Image.open(BytesIO(raw)) as source:
        image = ImageOps.fit(
            source.convert("RGB"),
            (int(width), int(height)),
            method=Image.Resampling.LANCZOS,
        )
        tmp = path + ".ai_horde.tmp.jpg"
        try:
            image.save(tmp, format="JPEG", quality=92, optimize=True)
            # Small, valid images (e.g. flat-color test fixtures) can compress
            # below 5 KB. Validate non-empty output rather than imposing a
            # content-size heuristic that rejects legitimate images.
            if not os.path.isfile(tmp) or os.path.getsize(tmp) <= 0:
                return False
            os.replace(tmp, path)
            return True
        finally:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass


def generate(prompt, path, width, height, cfg=None, log=print):
    """Generate one image. False means disabled or provider/validation failure."""
    cfg = cfg or {}
    if not _enabled(cfg):
        return False
    try:
        width, height = int(width), int(height)
        if not (256 <= width <= 2048 and 256 <= height <= 2048):
            log("AI Horde skipped: dimensions outside safe bounds")
            return False
        # Horde dimensions should be modest and aligned to 64px. Upscaling/cropping
        # to the requested video frame happens locally after the result is validated.
        scale = min(1.0, 768.0 / max(width, height))
        gen_w = max(256, int(round((width * scale) / 64.0)) * 64)
        gen_h = max(256, int(round((height * scale) / 64.0)) * 64)
        while gen_w * gen_h > 786432:
            if gen_w >= gen_h:
                gen_w -= 64
            else:
                gen_h -= 64
        payload = {
            "prompt": str(prompt or "")[:1800],
            "params": {
                "width": gen_w,
                "height": gen_h,
                "steps": 20,
                "n": 1,
                "sampler_name": "k_euler",
                "cfg_scale": 7.0,
                "karras": True,
            },
            "nsfw": False,
            "censor_nsfw": True,
            "models": ["stable_diffusion"],
            "r2": False,
        }
        response = requests.post(
            API_BASE + "/generate/async",
            headers=_headers(cfg),
            json=payload,
            timeout=SUBMIT_TIMEOUT,
        )
        if response.status_code != 202:
            log("AI Horde submit rejected (HTTP %s)" % response.status_code)
            return False
        job_id = str((response.json() or {}).get("id") or "").strip()
        if not job_id or len(job_id) > 128:
            log("AI Horde returned an invalid job id")
            return False
        deadline = time.monotonic() + MAX_WAIT
        while time.monotonic() < deadline:
            time.sleep(min(3, max(0, deadline - time.monotonic())))
            check = requests.get(
                API_BASE + "/generate/check/" + job_id,
                headers=_headers(cfg),
                timeout=POLL_TIMEOUT,
            )
            if check.status_code != 200:
                log("AI Horde status check failed (HTTP %s)" % check.status_code)
                return False
            state = check.json() or {}
            if state.get("faulted"):
                log("AI Horde generation faulted")
                return False
            if state.get("done"):
                break
        else:
            log("AI Horde timed out; job left alone (no duplicate submission)")
            return False
        result = requests.get(
            API_BASE + "/generate/status/" + job_id,
            headers=_headers(cfg),
            timeout=POLL_TIMEOUT,
        )
        if result.status_code != 200:
            log("AI Horde result fetch failed (HTTP %s)" % result.status_code)
            return False
        generations = (result.json() or {}).get("generations") or []
        if not generations or not isinstance(generations[0], dict):
            log("AI Horde completed without an image")
            return False
        raw = _decode_image(generations[0].get("img"))
        if raw is None:
            log("AI Horde returned invalid or unsupported image data")
            return False
        if not _save_image(raw, path, width, height):
            log("AI Horde image validation/save failed")
            return False
        return True
    except (requests.RequestException, ValueError, TypeError, OSError) as exc:
        log("AI Horde provider error: %s" % str(exc)[:160])
        return False
    except Exception as exc:
        log("AI Horde image rejected: %s" % str(exc)[:160])
        return False
