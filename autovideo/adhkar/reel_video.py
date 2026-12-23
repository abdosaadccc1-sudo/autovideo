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


def build_reel(cat_index, dhikr_id=None, raw_path=None, outdir=None, work_dir=None,
               audio_default=None, runner=subprocess.run, opener=None,
               stamp_time=None, choose=random.choice, image_fn=None):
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

    custom = audio_default or AUDIO_DEFAULT
    audio, speed = custom, "atempo=1.25"
    audio_source = "custom"
    # التصنيف 1 كان بياخد ملف محلي ثابت (custom_audio.mp3) مش موجود في الريبو،
    # فكان بيفشل على runner. لو الملف مش موجود: نفس مسار التنزيل المتحقق منه.
    need_fetch = cat_index != 1
    if cat_index == 1 and not os.path.isfile(custom):
        print("ADHKAR: custom_audio.mp3 not found - using the fetched recording "
              "for cat %d dhikr %s" % (cat_index, dhikr_id if dhikr_id is not None else "?"),
              flush=True)
        need_fetch = True
    if need_fetch:
        src = item.get("audio") or cat.get("audio")
        if not src and cat_index == 1:
            # التصنيف 1 مالوش تسجيل خاص (كان معتمد على الملف المحلي): أول تصنيف
            # عنده تسجيل، وبنسجّل السبب. باقي التصنيفات لسه بترمي زي الأول.
            for other in data:
                if other.get("audio"):
                    src = other["audio"]
                    print("ADHKAR: cat %d has no audio of its own - using the recording of %r"
                          % (cat_index, other.get("category")), flush=True)
                    break
        if not src:
            raise ValueError("مفيش تسجيل صوتي للنوع ده")
        audio_source = "dhikr" if item.get("audio") else "category"
        audio = os.path.join(work_dir or WORK_DIR, "..", "adhkar_audio.mp3")
        fetch_audio(src, audio, opener=opener,
                    probe=lambda path: probe_duration(path, runner=runner))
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

    image_fn = image_fn or reel.make_image
    # الصوت طويل وبيضم مجموعة أذكار؛ مش بننسبه لذكر واحد بعينه
    lines, font_size = image_fn(cat["category"],
                                reel.wrap_text_for_image(item["text"]),
                                item.get("count", 1), image)

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-loop", "1", "-framerate", "25", "-i", image,
           "-i", audio,
           "-map", "0:v:0", "-map", "1:a:0",
           "-t", str(duration),
           "-c:v", "libx264", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", "-r", "25",
           "-filter:a", speed, "-c:a", "aac", "-b:a", "128k",
           "-shortest", "-movflags", "+faststart",
           output]
    runner(cmd, check=True)

    if not os.path.isfile(output) or os.path.getsize(output) < 10000:
        raise RuntimeError("فشل التحقق من ملف الفيديو")
    img_out = os.path.join(out, "adhkar_" + stamp + ".png")
    shutil.copy2(image, img_out)

    return {"video": output, "image": img_out, "category": cat["category"],
            "dhikr_id": item["id"], "text_chars": len(reel.wrap_text_for_image(item["text"])),
            "lines": lines, "font_size": font_size,
            "audio_duration": round(duration, 3), "audio_source": audio_source,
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
