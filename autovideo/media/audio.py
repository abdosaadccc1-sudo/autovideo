"""الصوت: قياس المستوى، وكشف التعليق الضايع، وتوليد الصوت من النص (edge-tts)."""
import os
import re
import subprocess

from autovideo import config
from autovideo.errors import PermanentError
from autovideo.media.video import duration

# مهلة edge-tts للمشهد الواحد: 600 ثانية كانت بتسيب المشهد معلّق 10 دقايق
TTS_TIMEOUT = 120


def has_audio(path):
    """الملف فيه مسار صوت؟"""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", path])
        return b"audio" in out
    except Exception:
        return False


def mean_volume(path, ss=None, t=None):
    """متوسط مستوى الصوت بالـ dB، أو None لو مقدرناش نقيسه."""
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats"]
    if ss is not None:
        cmd += ["-ss", "%.2f" % ss]
    if t is not None:
        cmd += ["-t", "%.2f" % t]
    cmd += ["-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=900)
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", r.stderr.decode("utf-8", "replace"))
    if not m:
        return None
    return float("-inf") if m.group(1) == "-inf" else float(m.group(1))


def voice_ok(path, ss=0.2, t=None):
    v = mean_volume(path, ss, t)
    return v is not None and v > -50.0


def silent_scenes(path, job, work=None):
    """أرقام المشاهد (من 0) اللي صوت التعليق فيها ضايع في الفيديو النهائي.

    بتتقاس قبل إضافة الموسيقى، عشان الموسيقى ماتغطيش على صوت ضايع.
    """
    work = work or config.WORK
    t = 0.0
    ip = os.path.join(work, "intro_n.mp4")
    if os.path.exists(ip):
        t += duration(ip)
    bad = []
    for i in range(len(job["scenes"])):
        d = duration(os.path.join(work, "%d.mp4" % i))
        if not voice_ok(path, t + 0.3, max(0.5, d - 1.0)):
            bad.append(i)
        t += d
    return bad


def _split_vtt(path, max_words=6):
    """يقسّم ملف الترجمة لأسطر قصيرة تنفع تترسم على الشاشة."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return []
    blocks = []
    for chunk in raw.split("\n\n"):
        lines = [x.strip() for x in chunk.splitlines() if x.strip()]
        times = [x for x in lines if "-->" in x]
        if not times:
            continue
        text = " ".join(x for x in lines if "-->" not in x and not x.isdigit())
        text = re.sub(r"<[^>]+>", "", text).strip()
        if text:
            blocks.append((times[0], text))
    out = []
    for stamp, text in blocks:
        words = text.split()
        for k in range(0, len(words), max_words):
            out.append((stamp, " ".join(words[k:k + max_words])))
    return out


def make_audio_edge(i, scene, work=None, voice=None, rate=None, cfg=None):
    """صوت المشهد من edge-tts + ملف ترجمة. بيرجع مسار mp3.

    cfg بيتقرا منه الصوت والسرعة، ولو مش متمرر بنستخدم config.CFG زي باقي
    موديولات الميديا.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    voice = voice or cfg.get("voice", "ar-EG-ShakirNeural")
    rate = rate if rate is not None else cfg.get("tts_rate")
    mp3 = os.path.join(work, "%d.mp3" % i)
    vtt = os.path.join(work, "%d.vtt" % i)
    text = str(scene.get("tts") or scene.get("narration") or "").strip()
    if not text:
        raise PermanentError("مفيش نص للمشهد %d" % (i + 1))
    cmd = ["edge-tts", "--voice", voice, "--text", text, "--write-media", mp3,
           "--write-subtitles", vtt]
    if rate:
        cmd += ["--rate", str(rate)]
    try:
        subprocess.run(cmd, check=True, timeout=TTS_TIMEOUT)
    except FileNotFoundError:
        raise PermanentError("edge-tts مش متسطّب على الجهاز")
    if not os.path.exists(mp3) or os.path.getsize(mp3) < 1000:
        raise PermanentError("edge-tts ما أنتجش صوت للمشهد %d" % (i + 1))
    return mp3
