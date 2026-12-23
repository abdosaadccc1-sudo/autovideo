"""الصوت: قياس المستوى، وكشف التعليق الضايع، وتوليد الصوت من النص (edge-tts)."""
import os
import re
import subprocess

from autovideo import config
from autovideo.errors import PermanentError
from autovideo.media.video import duration

# مهلة edge-tts للمشهد الواحد: 600 ثانية كانت بتسيب المشهد معلّق 10 دقايق
TTS_TIMEOUT = 120


class _BadVoice(Exception):
    """الصوت رجع ملف فاضي أو ناقص: نجرب الصوت البديل بدل ما نوقف التشغيل."""

# الصوت الافتراضي: فصحى سعودية رجالية، بسرعة 100 كلمة/دقيقة تقريبًا.
# المقاسات الحقيقية على عيّنة 119 كلمة فصحى:
#   ar-EG-ShakirNeural (القديم) بدون تعديل: 146 كلمة/دقيقة
#   ar-SA-HamedNeural بدون تعديل: 126، وبـ-20%: 101، وبـ-25%: 95
DEFAULT_VOICE = "ar-SA-HamedNeural"
# صوت بديل بنفس اللهجة (فصحى سعودية) لو الأول فشل أو رجع ملف فاضي.
# ar-EG-ShakirNeural كان بيرجع ملفات صفر بايت أحيانًا، والتشغيل كان بيقف عشانه.
VOICE_FALLBACK = "ar-SA-ZariyahNeural"
DEFAULT_RATE = "-20%"
DEFAULT_PITCH = "-2Hz"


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


def make_audio(i, scene, work=None, cfg=None):
    """التعليق الصوتي: Azure لو متظبط، وإلا edge-tts، والرجوع ليه لو Azure فشل.

    البناء مايقفش عشان الصوت: مفتاح ناقص أو Azure رفض مشهد -> نفس المشهد
    بيتعمل بالصوت المجاني.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    provider = str(cfg.get("tts_provider") or "azure").strip().lower()
    if provider == "azure":
        from autovideo.media import azure_tts
        if not azure_tts.available(cfg):
            print("TTS azure: no key/region - using edge-tts", flush=True)
        else:
            path = azure_tts.make_audio(i, scene, work, cfg)
            if path:
                return path
            print("TTS azure failed on scene %d - falling back to edge-tts" % (i + 1),
                  flush=True)
    return make_audio_edge(i, scene, work, cfg=cfg)


def silent_scenes(path, job, work=None):
    """أرقام المشاهد (من 0) اللي صوت التعليق فيها ضايع في الفيديو النهائي.

    بتتقاس قبل إضافة الموسيقى، عشان الموسيقى ماتغطيش على صوت ضايع.
    """
    work = work or config.WORK
    scenes = job.get("scenes") or []
    # أوقات بداية المشاهد في التايم لاين النهائي، محسوبة وقت الدمج بالظبط
    # (بتفرق عن جمع المدد لأن كل انتقال بياكل 0.5 ثانية)
    starts = job.get("scene_starts") or []
    if len(starts) != len(scenes):
        starts = []
    t = 0.0
    ip = os.path.join(work, "intro_n.mp4")
    if os.path.exists(ip):
        t += duration(ip)
    bad = []
    for i in range(len(scenes)):
        d = duration(os.path.join(work, "%d.mp4" % i))
        at = starts[i] if starts else t
        if not voice_ok(path, at + 0.3, max(0.5, d - 1.0)):
            bad.append(i)
        t += d - 0.5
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
    voice = voice or cfg.get("voice") or DEFAULT_VOICE
    rate = rate if rate is not None else (cfg.get("voice_rate")
                                          or cfg.get("tts_rate") or DEFAULT_RATE)
    pitch = cfg.get("voice_pitch") or DEFAULT_PITCH
    mp3 = os.path.join(work, "%d.mp3" % i)
    vtt = os.path.join(work, "%d.vtt" % i)
    text = str(scene.get("tts") or scene.get("narration") or "").strip()
    if not text:
        raise PermanentError("مفيش نص للمشهد %d" % (i + 1))

    def _synth(v):
        # لازم علامة = في --rate/--pitch، لأن argparse بياخد "-20%" كخيار
        cmd = ["edge-tts", "--voice", v, "--text", text, "--write-media", mp3,
               "--write-subtitles", vtt, "--rate=%s" % rate, "--pitch=%s" % pitch]
        subprocess.run(cmd, check=True, capture_output=True, text=True,
                       timeout=TTS_TIMEOUT)
        if not os.path.exists(mp3) or os.path.getsize(mp3) < 1000:
            # الأمر رجع بنجاح والصوت ما اتعملش (صفر بايت) - صوت بايظ
            raise _BadVoice("edge-tts returned an empty file for %s" % v)

    used = voice
    try:
        _synth(voice)
    except FileNotFoundError:
        raise PermanentError("edge-tts مش متسطّب على الجهاز")
    except (_BadVoice, subprocess.CalledProcessError) as e:
        # صوت بايظ مايوقفش التشغيل: بنجرب الصوت البديل مرة واحدة
        if voice == VOICE_FALLBACK:
            raise PermanentError("edge-tts فشل بالصوت %s: %s" % (voice, e))
        print("TTS: voice %s failed on scene %d, using fallback %s"
              % (voice, i + 1, VOICE_FALLBACK), flush=True)
        used = VOICE_FALLBACK
        try:
            _synth(VOICE_FALLBACK)
        except (_BadVoice, subprocess.CalledProcessError) as e2:
            raise PermanentError("edge-tts فشل بالصوتين %s و%s: %s"
                                 % (voice, VOICE_FALLBACK, e2))
    if not os.path.exists(mp3) or os.path.getsize(mp3) < 1000:
        raise PermanentError("edge-tts ما أنتجش صوت للمشهد %d" % (i + 1))
    # نفس سطر Azure بالظبط: الصوت اللي اتنطق فعلاً، الحروف، والثواني. من غير
    # السطر ده مفيش طريقة تعرف بيها هل فرق السرعة بين تشغيلين جه من الصوت ولا من
    # النص: حروف/ثانية بتتقارن بين التشغيلات.
    try:
        secs = duration(mp3)
    except Exception:
        secs = 0.0
    print("TTS %s scene %d: %d chars, %.1fs"
          % (used, i + 1, len(text), secs), flush=True)
    return mp3
