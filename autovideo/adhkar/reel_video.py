"""تجميع ريل الذكر: صورة ثابتة + الصوت = فيديو في مجلد التنزيلات."""
import argparse
import datetime
import os
import random
import shutil
import subprocess
import urllib.parse
import urllib.request

from autovideo import config
from autovideo.adhkar import library, reel
from autovideo.media import brand

AUDIO_DEFAULT = os.path.join(config.BASE, "custom_audio.mp3")
OUT_DIR = config.adhkar_dir()
WORK_DIR = os.path.join(config.BASE, "work", "adhkar_reel")
UA = {"User-Agent": "Mozilla/5.0"}


def probe_duration(path, runner=subprocess.run):
    r = runner(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", path],
               capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


MIN_AUDIO_BYTES = 20 * 1024
MIN_AUDIO_SECS = 1.0
MAX_AUDIO_SECS = 3 * 3600.0
# بدايات ملفات صوت حقيقية: mp3 بـID3 أو بإطار، وOgg/FLAC/WAV
AUDIO_MAGIC = (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa",
               b"OggS", b"fLaC", b"RIFF")


def audio_problem(body, ctype=""):
    """سبب رفض جسم التنزيل، أو "" لو شكله ملف صوت فعلاً.

    الحالة اللي بيمنعها: raw.githubusercontent رجّع صفحة HTML أو جسم فاضي،
    والملف اتسلّم لـffprobe على طول فمات بكود 1 من غير سبب واضح.
    """
    data = bytes(body or b"")
    head = data[:16]
    if not data:
        return "empty body"
    if len(data) < MIN_AUDIO_BYTES:
        return "body too small (%d bytes)" % len(data)
    if "html" in str(ctype).lower() or "json" in str(ctype).lower():
        return "content-type %r instead of audio" % (ctype,)
    if head.lstrip()[:1] == b"<":
        return "HTML/XML page instead of audio"
    if head[:1] in (b"{", b"["):
        return "JSON body instead of audio"
    if not any(head.startswith(m) for m in AUDIO_MAGIC):
        return "no audio header"
    return ""


def fetch_audio(src, dest, opener=None, log=print, probe=None, attempts=2):
    """تنزيل تسجيل النوع من GitHub، بعد التأكد إنه ملف صوت فعلاً.

    مابيرجعش ملف غير متحقق منه أبدًا: الحجم والبايتات الأولى ونوع المحتوى
    بيتفحصوا، وبعدها ffprobe لازم يقرا مدة معقولة. لو فشل: محاولة تانية،
    وبعدها استثناء فيه الرابط والدليل.
    """
    src = str(src or "")
    url = library.AUDIO_BASE + (urllib.parse.quote(src) if src.startswith("/")
                                else "/" + urllib.parse.quote(src))
    opener = opener or (lambda u: urllib.request.urlopen(
        urllib.request.Request(u, headers=UA), timeout=120))
    probe = probe or probe_duration
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    attempts = max(1, int(attempts))
    evidence = []
    for attempt in range(1, attempts + 1):
        ctype, body = "", b""
        try:
            with opener(url) as r:
                headers = getattr(r, "headers", None)
                ctype = str((headers.get("Content-Type")
                             if hasattr(headers, "get") else "") or "")
                body = r.read()
        except Exception as e:
            evidence.append("attempt %d: download error %r" % (attempt, e))
            log("adhkar audio attempt %d/%d failed: %r" % (attempt, attempts, e))
            continue

        why = audio_problem(body, ctype)
        if why:
            evidence.append("attempt %d: %s, %d bytes, first bytes %r, content-type %r"
                            % (attempt, why, len(body or b""),
                               bytes((body or b"")[:16]), ctype))
            log("adhkar audio attempt %d/%d rejected: %s (%d bytes, %r)"
                % (attempt, attempts, why, len(body or b""),
                   bytes((body or b"")[:16])))
            continue

        try:
            with open(dest, "wb") as f:
                f.write(body)
            secs = float(probe(dest))
        except Exception as e:
            evidence.append("attempt %d: ffprobe could not read it (%r)" % (attempt, e))
            log("adhkar audio attempt %d/%d: ffprobe failed on the download (%r)"
                % (attempt, attempts, e))
            continue
        if not (MIN_AUDIO_SECS <= secs <= MAX_AUDIO_SECS):
            evidence.append("attempt %d: duration %.1fs is out of range" % (attempt, secs))
            log("adhkar audio attempt %d/%d: duration %.1fs is not sane"
                % (attempt, attempts, secs))
            continue
        log("adhkar audio: %d bytes, %.1fs from %s" % (len(body), secs, url))
        return dest

    try:
        os.remove(dest)
    except OSError:
        pass
    raise RuntimeError("تعذر تنزيل تسجيل صوت صالح من %s بعد %d محاولات: %s"
                       % (url, attempts, "; ".join(evidence) or "بدون تفاصيل"))


def verse_audio(dest, runner=subprocess.run, cfg=None):
    """آية الأعراف 205 بصوت المشروع نفسه (edge-tts) فقط.

    ممنوع صوت قارئ أو تسجيل خارجي من غير ترخيص موثق (M-036/M-037)،
    فالمصدر الوحيد هنا هو صوت المشروع الافتراضي.
    """
    from autovideo.media.audio import DEFAULT_VOICE
    cfg = cfg or {}
    voice = str(cfg.get("voice") or DEFAULT_VOICE).strip()
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    runner(["edge-tts", "--voice", voice, "--text", reel.VERSE,
            "--write-media", dest], check=True, capture_output=True, text=True)
    if not os.path.isfile(dest) or os.path.getsize(dest) < 1000:
        raise RuntimeError("فشل توليد صوت الآية بصوت المشروع")
    return dest


def speech_audio(text, dest, runner=subprocess.run, cfg=None, log=print):
    """صوت المشروع (edge-tts) لنص الذكر - بديل التسجيل المنزّل.

    نفس قاعدة verse_audio: ممنوع تسجيل خارجي من غير ترخيص موثق. التسجيلات
    اللي كنا بننزّلها من مكتبة الأذكار (و mp3quran في الشورت) هي اللي عملت
    مطالبة حقوق عند ميتا وكتمت الريل. لو edge-tts فشل بنعمل صمت بنفس المدة
    المقدّرة، عشان الفيديو مايفشلش والنشر مايتوقفش.
    """
    from autovideo.media.audio import DEFAULT_VOICE
    cfg = cfg or {}
    voice = str(cfg.get("voice") or DEFAULT_VOICE).strip()
    text = str(text or "").strip()
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    if text:
        try:
            runner(["edge-tts", "--voice", voice, "--text", text,
                    "--write-media", dest], check=True, capture_output=True, text=True)
            if os.path.isfile(dest) and os.path.getsize(dest) >= 1000:
                return dest
            log("ADHKAR: edge-tts رجّع ملف صغير - صمت بدل الصوت")
        except Exception as e:
            log("ADHKAR: edge-tts فشل (%r) - صمت بدل الصوت" % (e,))
    secs = max(3.0, min(60.0, len(text) / 12.0)) if text else 5.0
    runner(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=mono", "-t", "%.2f" % secs,
            "-c:a", "libmp3lame", "-q:a", "4", dest],
           check=True, capture_output=True, text=True)
    return dest


def build_reel(cat_index, dhikr_id=None, raw_path=None, outdir=None, work_dir=None,
               audio_default=None, runner=subprocess.run, opener=None,
               stamp_time=None, choose=random.choice, image_fn=None, verse_fn=None,
               cfg=None):
    """يبني ريل لذكر واحد من تصنيف. بيرجع dict فيه المسارات والأرقام."""
    data = library.raw(raw_path)
    if not 0 <= cat_index < len(data):
        raise ValueError("رقم التصنيف غير صحيح")

    cat = data[cat_index]
    items = cat.get("array", [])
    if dhikr_id is not None:
        items = [x for x in items if x.get("id") == dhikr_id]
    if not items:
        raise ValueError("لا يوجد ذكر مطابق")
    item = choose(items)

    # المسار المعتمد (اختياري): شورت كامل — غلاف + كرتين + تلاوة الروم ١٧–٢٠.
    # بيتفعّل بـADHKAR_SHORT=1 أو shorts=True، ومقفول افتراضيًا عشان المسار
    # القديم وتستاته تفضل زي ما هي.
    if os.environ.get("ADHKAR_SHORT") == "1":
        from . import short as _shorts
        _outdir = outdir or config.adhkar_dir()
        os.makedirs(_outdir, exist_ok=True)
        _stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        _work = os.path.join(config.BASE, "work", "adhkar_short")
        _mp4 = _shorts.build_short(cat_index, out=os.path.join(_outdir, "adhkar_%s.mp4" % _stamp),
                                   work=_work, base_dir=config.BASE, dhikr_id=dhikr_id)
        return {"video": _mp4, "image": os.path.join(_work, "cards", "0000.png"),
                "category": cat["category"], "dhikr_id": int(dhikr_id or 0), "text_chars": 0, "lines": 0,
                "font_size": 0, "audio_duration": 0.0, "verse": "الروم ١٧-٢٠",
                "verse_duration": 0.0, "audio_source": "mp3quran:yasser-aldosari",
                "video_size": os.path.getsize(_mp4)}

    # الصوت = صوت المشروع بس (edge-tts). التسجيل المنزّل من مكتبة الأذكار
    # (AUDIO_BASE + audio_path) اتشال: هو اللي عمل مطالبة حقوق عند ميتا
    # وكتم ريل «أذكار الاستيقاظ من النوم». audio_default/opener لسه في
    # التوقيع للتوافق، بس مش بيستخدموا.
    audio = os.path.join(work_dir or WORK_DIR, "adhkar_tts.mp3")
    speech_audio(item.get("text") or "", audio, runner=runner, cfg=cfg)
    audio_source = "tts"
    speed = "anull"

    duration = probe_duration(audio, runner=runner)

    work = work_dir or WORK_DIR
    out = outdir or OUT_DIR
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)

    stamp = (stamp_time or datetime.datetime.now()).strftime("%Y%m%d_%H%M%S")
    image = os.path.join(work, "still_" + stamp + ".png")
    output = os.path.join(out, "adhkar_" + stamp + ".mp4")

    brand.assert_no_old_name(cat["category"], item["text"])
    image_fn = image_fn or reel.make_image
    # الصوت طويل وبيضم مجموعة أذكار؛ مش بننسبه لذكر واحد بعينه
    lines, font_size = image_fn(cat["category"],
                                reel.wrap_text_for_image(item["text"]),
                                item.get("count", 1), image)

    verse = os.path.join(work, "verse_205.mp3")
    (verse_fn or (lambda d: verse_audio(d, runner=runner)))(verse)
    verse_secs = probe_duration(verse, runner=runner)
    total = verse_secs + duration
    # حركة هادية: زوم بطيء على الصورة طول الفيديو، والآية في البداية
    # بصوت المشروع ثم صوت الذكر.
    zoom = ("scale=2160:3840,zoompan=z='min(zoom+0.0003,1.08)'"
            ":d=%d:s=1080x1920:fps=25" % max(1, int(total * 25)))
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-loop", "1", "-framerate", "25", "-i", image,
           "-i", verse, "-i", audio,
           "-filter_complex",
           "[0:v]%s[v];[1:a]aresample=44100[va];"
           "[2:a]%s,aresample=44100[da];[va][da]concat=n=2:v=0:a=1[a]"
           % (zoom, speed),
           "-map", "[v]", "-map", "[a]",
           "-t", str(total),
           "-c:v", "libx264", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", "-r", "25",
           "-c:a", "aac", "-b:a", "128k",
           "-movflags", "+faststart",
           output]
    runner(cmd, check=True)

    if not os.path.isfile(output) or os.path.getsize(output) < 10000:
        raise RuntimeError("فشل التحقق من ملف الفيديو")
    img_out = os.path.join(out, "adhkar_" + stamp + ".png")
    shutil.copy2(image, img_out)

    return {"video": output, "image": img_out, "category": cat["category"],
            "dhikr_id": item["id"], "text_chars": len(reel.wrap_text_for_image(item["text"])),
            "lines": lines, "font_size": font_size,
            "audio_duration": round(duration, 3), "verse": reel.VERSE_REF,
            "verse_duration": round(verse_secs, 3), "audio_source": audio_source,
            "video_size": os.path.getsize(output)}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cat", type=int, required=True)
    p.add_argument("--dhikr", type=int)
    p.add_argument("--out", default=None, help="مجلد الحفظ (الافتراضي من الإعدادات)")
    args = p.parse_args(argv)

    r = build_reel(args.cat, args.dhikr, outdir=args.out)
    print("VIDEO:", r["video"])
    print("CATEGORY:", r["category"])
    print("DHIKR_ID:", r["dhikr_id"])
    print("TEXT_CHARS:", r["text_chars"])
    print("TEXT_LINES:", r["lines"])
    print("FONT_SIZE:", r["font_size"])
    print("AUDIO_DURATION:", r["audio_duration"])
    print("VIDEO_SIZE:", r["video_size"])
    print("PUBLISHING: DISABLED")
    return r


if __name__ == "__main__":
    main()
