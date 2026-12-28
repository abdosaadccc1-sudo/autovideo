"""Optional AI Horde image provider.

Disabled unless ai_horde_enabled is explicitly true. Uses existing
requests/Pillow dependencies and never publishes media.
"""
import base64, binascii, os, time
import requests

API_BASE = "https://aihorde.net/api/v2"
CLIENT_AGENT = "AutoVideo:1.0:https://github.com/abdosaadccc1-sudo/autovideo"
SUBMIT_TIMEOUT = 20
POLL_TIMEOUT = 15
MAX_WAIT = 120
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class AIHordeUncertain(Exception):
    """A submit may have been accepted, but its final state is unknown."""


def _enabled(cfg):
    return bool((cfg or {}).get("ai_horde_enabled") is True)


def _api_key(cfg):
    return str((cfg or {}).get("ai_horde_api_key") or os.environ.get("AI_HORDE_API_KEY") or "").strip()


def _headers(cfg):
    return {"apikey": _api_key(cfg), "Client-Agent": CLIENT_AGENT, "Accept": "application/json"}


def _decode_image(value):
    if not isinstance(value, str) or not value:
        return None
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
        image = ImageOps.fit(source.convert("RGB"), (int(width), int(height)),
                             method=Image.Resampling.LANCZOS)
        tmp = path + ".ai_horde.tmp.jpg"
        try:
            image.save(tmp, format="JPEG", quality=92, optimize=True)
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
    """Generate one image. Raises AIHordeUncertain if a submission may still run."""
    cfg = cfg or {}
    if not _enabled(cfg):
        return False
    if not _api_key(cfg) or _api_key(cfg) == "0000000000":
        log("AI Horde skipped: configure a registered API key; anonymous prompts are shared publicly")
        return False

    submission_may_exist = False
    try:
        width, height = int(width), int(height)
        if not (256 <= width <= 2048 and 256 <= height <= 2048):
            log("AI Horde skipped: dimensions outside safe bounds")
            return False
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
            "params": {"width": gen_w, "height": gen_h, "steps": 20, "n": 1,
                       "sampler_name": "k_euler", "cfg_scale": 7.0, "karras": True},
            "nsfw": False, "censor_nsfw": True, "shared": False,
            # Leave models unrestricted: Horde model names are dynamic and
            # "stable_diffusion" is not a guaranteed worker model identifier.
            "r2": False,
        }
        # A timeout here is ambiguous: the server may have accepted the request.
        submission_may_exist = True
        response = requests.post(API_BASE + "/generate/async", headers=_headers(cfg),
                                 json=payload, timeout=SUBMIT_TIMEOUT)
        if response.status_code != 202:
            # A gateway/server timeout can happen after the service accepted
            # the job. Do not classify these as a definite rejection or allow
            # another scene retry to enqueue duplicate work.
            if response.status_code in (408, 425) or response.status_code >= 500:
                raise AIHordeUncertain("submit returned ambiguous HTTP %s" % response.status_code)
            submission_may_exist = False
            log("AI Horde submit rejected (HTTP %s)" % response.status_code)
            return False
        job_id = str((response.json() or {}).get("id") or "").strip()
        if not job_id or len(job_id) > 128:
            raise AIHordeUncertain("accepted submission returned no usable job id")

        deadline = time.monotonic() + MAX_WAIT
        while time.monotonic() < deadline:
            time.sleep(min(3, max(0, deadline - time.monotonic())))
            check = requests.get(API_BASE + "/generate/check/" + job_id,
                                 headers=_headers(cfg), timeout=POLL_TIMEOUT)
            if check.status_code != 200:
                raise AIHordeUncertain("status check failed after accepted submission")
            state = check.json() or {}
            if state.get("faulted"):
                submission_may_exist = False
                log("AI Horde generation faulted")
                return False
            if state.get("done"):
                break
        else:
            raise AIHordeUncertain("generation still unresolved at queue deadline")

        result = requests.get(API_BASE + "/generate/status/" + job_id,
                              headers=_headers(cfg), timeout=POLL_TIMEOUT)
        if result.status_code != 200:
            raise AIHordeUncertain("result fetch failed after completion signal")
        generations = (result.json() or {}).get("generations") or []
        if not generations or not isinstance(generations[0], dict):
            submission_may_exist = False
            log("AI Horde completed without an image")
            return False
        raw = _decode_image(generations[0].get("img"))
        if raw is None:
            submission_may_exist = False
            log("AI Horde returned invalid or unsupported image data")
            return False
        if not _save_image(raw, path, width, height):
            submission_may_exist = False
            log("AI Horde image validation/save failed")
            return False
        submission_may_exist = False
        return True
    except AIHordeUncertain:
        raise
    except requests.RequestException as exc:
        if submission_may_exist:
            raise AIHordeUncertain("network outcome is ambiguous") from exc
        log("AI Horde provider error: %s" % str(exc)[:160])
        return False
    except (ValueError, TypeError, OSError) as exc:
        if submission_may_exist:
            raise AIHordeUncertain("submission outcome could not be verified") from exc
        log("AI Horde provider error: %s" % str(exc)[:160])
        return False
    except Exception as exc:
        if submission_may_exist:
            raise AIHordeUncertain("submission outcome could not be verified") from exc
        log("AI Horde image rejected: %s" % str(exc)[:160])
        return False
