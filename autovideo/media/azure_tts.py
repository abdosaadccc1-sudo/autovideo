"""صوت التعليق عبر Azure Speech (REST + SSML).

الصوت المجاني (edge-tts) بيبان صناعي، فبقى فيه مزود تاني: Azure Neural TTS
بمفتاح ومنطقة من الإعدادات. لو المفتاح أو المنطقة مش موجودين، أو Azure فشل
مرتين على مشهد، بنرجع لـedge-tts للمشهد ده - البناء مايقفش عشان الصوت.

كل مشهد طلب واحد، وبيرجع نفس اللي المسار بيتوقعه: mp3 بنفس الصيغة اللي
edge-tts بيطلعها (24kHz mono 48kbps) وملف vtt للترجمة المحروقة.
"""
import os
import threading
import time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import requests

from autovideo import config
from autovideo.media.audio import duration as mp3_duration

DEFAULT_VOICE = "ar-SA-HamedNeural"
# نفس صيغة edge-tts بالظبط، فمفيش أي تغيير في المسار اللي بعد كده
OUTPUT_FORMAT = "audio-24khz-48kbitrate-mono-mp3"
ENDPOINT = "https://%s.tts.speech.microsoft.com/cognitiveservices/v1"

RATE_LIMIT = 20          # Azure: 20 طلب في الدقيقة للفئة المجانية
RATE_WINDOW = 60.0
ATTEMPTS = 3             # محاولة + إعادتين
BACKOFF = (5, 15)
TIMEOUT = 60
CUE_WORDS = 6            # كلمات كل سطر ترجمة

_lock = threading.Lock()
_last = {"t": 0.0}


def min_gap():
    """أقل مسافة بين طلبين عشان نفضل تحت 20 طلب/دقيقة."""
    return RATE_WINDOW / float(RATE_LIMIT)


def _throttle(log=None):
    with _lock:
        now = time.time()
        wait = max(0.0, _last["t"] + min_gap() - now)
        _last["t"] = now + wait
    if wait > 0:
        time.sleep(wait)


def reset():
    """تصفير العدّاد (للاختبارات ولبداية تشغيل جديد)."""
    with _lock:
        _last["t"] = 0.0


def available(cfg=None):
    """فيه مفتاح ومنطقة؟ من غيرهم مفيش Azure خالص."""
    cfg = config.CFG if cfg is None else cfg
    return bool(str(cfg.get("azure_speech_key") or "").strip()
                and str(cfg.get("azure_speech_region") or "").strip())


def voice(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    return str(cfg.get("azure_voice") or DEFAULT_VOICE).strip()


def ssml(text, voice_name=None, cfg=None):
    """SSML آمن: أي & أو < أو > أو " في النص بتتحول لكيانات XML.

    من غير كده جملة فيها &quot; أو & كانت هتكسر الطلب كله.
    """
    cfg = config.CFG if cfg is None else cfg
    name = voice_name or voice(cfg)
    lang = "-".join(name.split("-")[:2]) or "ar-SA"
    body = escape(str(text or ""), {'"': "&quot;", "'": "&apos;"})
    return ("<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
            "xml:lang='%s'><voice name='%s'>%s</voice></speak>" % (lang, name, body))


def _post(text, path, cfg, log=print):
    """طلب واحد. بيرجع True لو اتحفظ الملف، وبيرمي على 429 بعد المحاولات."""
    key = str(cfg.get("azure_speech_key") or "").strip()
    region = str(cfg.get("azure_speech_region") or "").strip()
    url = ENDPOINT % region
    headers = {"Ocp-Apim-Subscription-Key": key,
               "Content-Type": "application/ssml+xml",
               "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
               "User-Agent": "autovideo/1.0"}
    body = ssml(text, cfg=cfg).encode("utf-8")
    last = None
    for attempt in range(1, ATTEMPTS + 1):
        _throttle()
        try:
            r = requests.post(url, headers=headers, data=body, timeout=TIMEOUT)
        except requests.RequestException as e:
            last = e
            log("TTS azure attempt %d/%d: network error %r" % (attempt, ATTEMPTS, e))
        else:
            if r.status_code == 200 and len(r.content) > 1000:
                with open(path, "wb") as f:
                    f.write(r.content)
                return True
            last = "HTTP %s" % r.status_code
            log("TTS azure attempt %d/%d: HTTP %s%s"
                % (attempt, ATTEMPTS, r.status_code,
                   " (quota/rate - retrying)" if r.status_code == 429 else ""))
            if r.status_code in (400, 401, 403):
                return False          # مفتاح غلط أو طلب غلط: مفيش فايدة من الإعادة
        if attempt < ATTEMPTS:
            time.sleep(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
    log("TTS azure: gave up (%s)" % (last,))
    return False


def _vtt(text, total, path):
    """ملف ترجمة تقديري: Azure REST مابيرجعش أوقات الكلمات.

    بنقسّم النص لمجموعات صغيرة وبنوزّع المدة على نسب الحروف، فالترجمة بتطلع
    متزامنة تقريبًا مع الكلام. لو عايز توقيت مضبوط بالكلمة محتاج SDK.
    """
    words = str(text or "").split()
    if not words or total <= 0:
        return False
    cues, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= CUE_WORDS:
            cues.append(" ".join(cur))
            cur = []
    if cur:
        cues.append(" ".join(cur))
    weights = [max(1, len(c)) for c in cues]
    total_w = float(sum(weights))

    def ts(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return "%02d:%02d:%02d.%03d" % (h, m, s, ms)

    lines = ["WEBVTT", ""]
    t = 0.0
    for cue, w in zip(cues, weights):
        d = total * w / total_w
        lines += ["%s --> %s" % (ts(t), ts(min(total, t + d))), cue, ""]
        t += d
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return True


def make_audio(i, scene, work=None, cfg=None, log=print):
    """mp3 + vtt لمشهد واحد عبر Azure. بيرجع المسار، أو None لو فشل.

    None معناها للمتصل: ارجع للمزود المجاني للمشهد ده.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    text = str(scene.get("tts") or scene.get("narration") or "").strip()
    if not text:
        return None
    mp3 = os.path.join(work, "%d.mp3" % i)
    vtt = os.path.join(work, "%d.vtt" % i)
    name = voice(cfg)
    if not _post(text, mp3, cfg, log=log):
        return None
    try:
        d = mp3_duration(mp3)
    except Exception:
        d = 0.0
    if d <= 0:
        return None
    _vtt(text, d, vtt)
    log("TTS azure %s scene %d: %d chars, %.1fs" % (name, i + 1, len(text), d))
    return mp3
