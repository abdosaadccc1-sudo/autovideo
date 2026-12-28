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
DEFAULT_VOICE = "ar-AE-HamdanNeural"
# صوت بديل بنفس اللهجة (فصحى سعودية) لو الأول فشل أو رجع ملف فاضي.
# ar-EG-ShakirNeural كان بيرجع ملفات صفر بايت أحيانًا، والتشغيل كان بيقف عشانه.
VOICE_FALLBACK = "ar-SA-HamedNeural"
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


QUIET_DB = -50.0     # أقل من كده = مفيش كلام فعلي في الملف
SILENT_RETRIES = 2   # محاولات إضافية بنفس الصوت قبل ما نفكر في صوت تاني


def voice_ok(path, ss=0.2, t=None):
    v = mean_volume(path, ss, t)
    return v is not None and v > QUIET_DB


def _level(path):
    """متوسط مستوى الملف كله، أو None لو مقدرناش نقيسه."""
    try:
        return mean_volume(path)
    except Exception:
        return None


def _is_silent(path):
    """(ساكت؟, المستوى). ملف صوت طوله سليم ومفيهوش كلام = ساكت."""
    v = _level(path)
    return (v is not None and v <= QUIET_DB), v


def _text_probe(text):
    """وصف قصير لنص المشهد: الطول وأول كلمة وأي حاجة غريبة في أولها."""
    import unicodedata
    t = str(text or "")
    words = t.split()
    first = words[0] if words else ""
    flags = []
    if first:
        if unicodedata.combining(first[0]):
            flags.append("starts with a diacritic")
        if first[0].isdigit() or first[0] in "٠١٢٣٤٥٦٧٨٩":
            flags.append("starts with a digit")
        if first[0] in "،,.!?؟؛:«»\"'()-":
            flags.append("starts with punctuation")
    return "%d chars, first word %r%s" % (
        len(t), first[:24], (" (" + ", ".join(flags) + ")") if flags else "")


def make_audio(i, scene, work=None, cfg=None, kind=None):
    """التعليق الصوتي: Azure لو متظبط، وإلا edge-tts، والرجوع ليه لو Azure فشل.

    البناء مايقفش عشان الصوت: مفتاح ناقص أو Azure رفض مشهد -> نفس المشهد
    بيتعمل بالصوت المجاني.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    provider = str(cfg.get("tts_provider") or "azure").strip().lower()
    voice = str(cfg.get("voice") or DEFAULT_VOICE).strip()
    if provider == "azure":
        from autovideo.media import azure_tts
        if not azure_tts.available(cfg):
            print("TTS azure: no key/region - using edge-tts", flush=True)
        else:
            path = azure_tts.make_audio(i, scene, work, cfg)
            if path:
                silent, level = _is_silent(path)
                if not silent:
                    return path
                print("TTS SILENT: scene %d measured %.1f dB from azure - trying edge-tts"
                      % (i + 1, level), flush=True)
                try:
                    os.remove(path)
                except OSError:
                    pass
            else:
                print("TTS azure failed on scene %d - falling back to edge-tts" % (i + 1),
                      flush=True)
    text = str(scene.get("tts") or scene.get("narration") or "")
    path = make_audio_edge(i, scene, work, cfg=cfg, kind=kind)
    silent, level = _is_silent(path)
    attempt = 1
    # الأول بنعيد بنفس الصوت: فيديو بصوتين مش مقبول، والفشل غالبًا عابر
    while silent and attempt <= SILENT_RETRIES:
        attempt += 1
        print("TTS SILENT: scene %d measured %.1f dB with %s (attempt %d/%d, %s) - "
              "retrying the same voice"
              % (i + 1, level, voice, attempt - 1, SILENT_RETRIES + 1, _text_probe(text)),
              flush=True)
        try:
            os.remove(path)
        except OSError:
            pass
        path = make_audio_edge(i, scene, work, cfg=cfg, kind=kind)
        silent, level = _is_silent(path)
    if not silent:
        if attempt > 1:
            spoke = VOICE_FALLBACK if scene.get("voice_fallback") else voice
            print("TTS SILENT: scene %d recovered with %s on attempt %d (%.1f dB)"
                  % (i + 1, spoke, attempt, level), flush=True)
        return path
    # نفس الصوت فشل كل المحاولات: بنجرب صوت تاني، والفيديو بيبقى مختلط الصوت
    print("TTS SILENT: scene %d measured %.1f dB with %s after %d attempts (%s) - "
          "trying %s" % (i + 1, level, voice, attempt, _text_probe(text), VOICE_FALLBACK),
          flush=True)
    path = make_audio_edge(i, scene, work, voice=VOICE_FALLBACK, cfg=cfg, kind=kind)
    silent, level = _is_silent(path)
    if silent:
        raise PermanentError(
            "صوت المشهد %d ساكت: %.1f dB حتى بعد %d محاولات بـ%s ومحاولة بـ%s - البناء "
            "وقف بدل ما يعمل فيديو من غير تعليق"
            % (i + 1, level, attempt, voice, VOICE_FALLBACK))
    try:
        scene["voice"] = VOICE_FALLBACK
        scene["voice_fallback"] = True
    except Exception:
        pass
    print("MIXED VOICE: scene %d narrated by %s after %d attempts with %s"
          % (i + 1, VOICE_FALLBACK, attempt, voice), flush=True)
    return path


MIN_NARR_WINDOW = 1.0   # أقل من كده مش قياس: النافذة بتتخطى بتحذير


def silent_scenes(path, job, work=None):
    """أرقام المشاهد (من 0) اللي صوت التعليق فيها ضايع في الفيديو النهائي.

    بتتقاس قبل إضافة الموسيقى، عشان الموسيقى ماتغطيش على صوت ضايع.

    الفحص بيمسك المشهد بس لو النافذة اتقاست فعلاً وطلعت ساكتة. النافذة اللي
    بتعدّي مدة الملف بتتقص عنده، واللي بتفضل أقل من ثانية أو مقدرناش نقيسها
    بتتطبع كتحذير ومش بتوقف البناء - الخطأ في الحساب مش دليل على صوت ضايع.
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
    # مدة الملف اللي بنقيسه: نوافذ المشاهد محسوبة على التايم لاين، وساعات
    # التعليق نفسه أقصر منه (آخر مشهد بيتقص عند نهاية الصوت)
    try:
        total = duration(path)
    except Exception:
        total = 0.0
    if total > 0:
        print("NARR file: %.1fs (%s)" % (total, os.path.basename(path)), flush=True)
    else:
        print("NARR file: duration unknown (%s)" % os.path.basename(path), flush=True)
    bad = []
    n = len(scenes)
    for i in range(n):
        d = duration(os.path.join(work, "%d.mp4" % i))
        at = starts[i] if starts else t
        # الحدود: أول مشهد بيتسحب عليه fade المقدمة، وآخر مشهد بيتسحب عليه
        # fade الخاتمة، فنبدأ بعد الـfade ونقف قبله بدل ما نتهم المقطع.
        begin = at + (0.5 if i == 0 else 0.3)
        end = at + (d - 0.9 if i == n - 1 else d - 0.7)
        if total > 0 and end > total:
            end = total
        length = end - begin
        if length < MIN_NARR_WINDOW:
            print("NARR scene %d: window %.1f-%.1fs (%.2fs) skipped - inconclusive, "
                  "not failing the build" % (i + 1, begin, max(begin, end),
                                             max(0.0, length)), flush=True)
            t += d - 0.5
            continue
        level = mean_volume(path, begin, length)
        if level is None:
            print("NARR scene %d: window %.1f-%.1fs could not be measured - "
                  "inconclusive, not failing the build"
                  % (i + 1, begin, begin + length), flush=True)
        else:
            print("NARR scene %d: window %.1f-%.1fs, mean %.1f dB"
                  % (i + 1, begin, begin + length, level), flush=True)
            if level <= QUIET_DB:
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


QURAN_MARKS = re.compile(r"[\u0610-\u061A\u06D6-\u06ED\u08D3-\u08FF\u0670]")
TATWEEL = re.compile("\u0640")
AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
TTS_SYMBOLS = {
    "ﷺ": "صَلَّى اللهُ عَلَيْهِ وَسَلَّمَ",
    "ﷲ": "الله",
    "ﷻ": "جَلَّ جَلَالُهُ",
    "﷽": "بِسْمِ اللهِ الرَّحْمَنِ الرَّحِيمِ",
    "ؓ": "رَضِيَ اللهُ عَنْهُ",
}
TTS_DIGITS = {"0": "صِفْر", "1": "وَاحِد", "2": "اِثْنَان", "3": "ثَلَاثَة",
              "4": "أَرْبَعَة", "5": "خَمْسَة", "6": "سِتَّة", "7": "سَبْعَة",
              "8": "ثَمَانِيَة", "9": "تِسْعَة"}


def normalize_for_tts(text, kind=None):
    """نص نضيف للمحرك قبل النطق.

    المحرك بيخمّن الحركات لما النص يبقى من غير تشكيل، وده مصدر معظم أخطاء
    النطق. التشكيل اللي في النص بيتساب زي ما هو، واللي بيتشال هو الحاجات
    اللي المحرك بينطقها غلط: الأرقام (بتتكتب بالحروف)، الرموز القرآنية
    (ﷺ وﷲ)، الحروف اللاتينية، التطويل، وعلامات الوقف.
    """
    t = str(text or "")
    for k, v in TTS_SYMBOLS.items():
        t = t.replace(k, v)
    t = TATWEEL.sub("", t)
    for i, ch in enumerate(AR_DIGITS):
        t = t.replace(ch, str(i))
    t = re.sub(r"\d+", lambda m: " ".join(TTS_DIGITS[d] for d in m.group(0)), t)
    t = re.sub(r"[A-Za-z]+", " ", t)
    t = QURAN_MARKS.sub("", t)
    t = re.sub(r"[*#_\[\]{}<>|/\\^~`=+@$%&]", " ", t)
    # قاموس النطق: تصحيحات كلمات بتيجي من التشغيل الحقيقي (pronunciation.json).
    # ملف مش موجود أو تالف = نص زي ما هو، والاستيراد متأخر عشان مفيش دورة.
    try:
        from autovideo.media.pronunciation import apply as _apply_lexicon
        t = _apply_lexicon(t, kind=kind)
    except Exception as e:
        print("pronunciation lexicon skipped: %s" % repr(e)[:100])
    return re.sub(r"\s+", " ", t).strip()


def make_audio_edge(i, scene, work=None, voice=None, rate=None, cfg=None, kind=None):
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
    text = normalize_for_tts(scene.get("tts") or scene.get("narration") or "", kind=kind)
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
    mixed = False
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
        mixed = True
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
    # علامة على المشهد: الفيديو ده بقى بصوتين، والبناء مش هينشره لوحده
    try:
        if mixed:
            scene["voice"] = VOICE_FALLBACK
            scene["voice_fallback"] = True
            print("MIXED VOICE: scene %d narrated by %s after %s failed"
                  % (i + 1, VOICE_FALLBACK, voice), flush=True)
        else:
            scene.pop("voice_fallback", None)
            scene.pop("voice", None)
    except Exception:
        pass
    try:
        secs = duration(mp3)
    except Exception:
        secs = 0.0
    print("TTS %s scene %d: %d chars, %.1fs"
          % (used, i + 1, len(text), secs), flush=True)
    return mp3
