"""الفيديو: ffprobe، ترجمة، تركيب المشاهد، الدمج، والمؤثرات الصوتية."""
import glob
import os
import random
import subprocess
import threading
import time

from autovideo import config
from autovideo.errors import PermanentError
from autovideo.media import captions


# ---------- قياس ----------

def duration(path):
    """مدة الملف بالثواني. بيرمي لو ffprobe فشل (نفس سلوك النسخة القديمة)."""
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", path])
    return float(out.strip())


def has_audio(path):
    """فيه مسار صوت فعلي في الملف؟ ffprobe واحد، رخيص."""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0", path])
        return bool(out.strip())          # bytes: b"" معناها مفيش مسار صوت
    except Exception:
        return False


def duration_or_zero(path):
    """زي duration بس بترجع 0.0 بدل ما ترمي."""
    try:
        return duration(path)
    except Exception:
        return 0.0


def _stream_durations(path):
    """(مدة الفيديو, مدة الصوت) من ffprobe بالثواني. None لو مش معروف."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,duration", "-of",
                            "default=nw=1", path],
                           capture_output=True, text=True, timeout=60)
    except Exception:
        return None, None
    v = a = None
    kind = None
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("codec_type="):
            kind = line.split("=", 1)[1]
        elif line.startswith("duration=") and kind:
            try:
                d = float(line.split("=", 1)[1])
            except ValueError:
                continue
            if kind == "video":
                v = d if v is None else max(v, d)
            elif kind == "audio":
                a = d if a is None else max(a, d)
    return v, a


def _diag_audio_lengths(parts, out, narr):
    """تشخيص: فين بتضيع ثواني التعليق بين القياس والملف المكتوب."""
    tv = ta = 0.0
    for i, p in enumerate(parts):
        v, a = _stream_durations(p)
        if v is None:
            print("NARR DIAG part %d: ffprobe failed" % i, flush=True)
            continue
        tv += v or 0.0
        ta += a or 0.0
        if a is None or (v - a) > 0.15:
            print("NARR DIAG part %d: video %.2fs audio %s diff %s"
                  % (i, v, "none" if a is None else "%.2fs" % a,
                     "?" if a is None else "%.2fs" % (v - a)), flush=True)
    print("NARR DIAG parts=%d sum video %.2fs sum audio %.2fs"
          % (len(parts), tv, ta), flush=True)
    nv, na = _stream_durations(out)
    print("NARR DIAG final video %s audio %s"
          % ("?" if nv is None else "%.2fs" % nv,
             "?" if na is None else "%.2fs" % na), flush=True)
    if os.path.exists(narr):
        mv, ma = _stream_durations(narr)
        print("NARR DIAG narration.m4a %s (sum of part audio %.2fs, diff %s)"
              % ("?" if ma is None else "%.2fs" % ma, ta,
                 "?" if ma is None else "%.2fs" % (ta - ma)), flush=True)
    else:
        print("NARR DIAG narration.m4a missing", flush=True)


def video_size(cfg=None):
    cfg = config.CFG if cfg is None else cfg
    res = str(cfg.get("video_res", "1280x720")).lower().split("x")
    try:
        return int(res[0]), int(res[1])
    except Exception:
        return 1280, 720


def fps(cfg=None):
    return 25


# ---------- الترجمة على الشاشة ----------

_SUBFONT = None


def font_candidates():
    """كل أماكن الخط العربي بالأولوية.

    font.ttf في جذر المشروع أول (نسخة الموبايل)، وبعده الخطوط
    المرفوعة مع الريبو في assets/fonts: تشغيل جيت هاب مالوش
    font.ttf لأن الملف في .gitignore، وكان النص كله بيتخطى هناك.
    """
    c = [os.path.join(config.BASE, "font.ttf")]
    c += sorted(glob.glob(os.path.join(config.BASE, "assets", "fonts", "*.ttf")))
    c += sorted(glob.glob(os.path.join(config.BASE, "assets", "fonts", "*.otf")))
    c += sorted(glob.glob(os.path.join(config.BASE, "fonts", "*.ttf")))
    c += sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    return c


def font_path():
    """أول خط موجود فعلاً، أو None مع سطر واضح في اللوج."""
    c = font_candidates()
    for f in c:
        if os.path.exists(f):
            return f
    print("NO FONT: no Arabic font found (tried %d paths: %s) - text "
          "cannot be drawn, so captions and the watermark will be missing"
          % (len(c), ", ".join(c[:3])), flush=True)
    return None


def sub_font():
    """أول خط عربي موجود: (المجلد، اسم الخط) أو False."""
    global _SUBFONT
    if _SUBFONT is None:
        c = font_candidates()
        _SUBFONT = False
        for f in c:
            if os.path.exists(f):
                try:
                    from PIL import ImageFont
                    _SUBFONT = (os.path.dirname(f),
                                ImageFont.truetype(f, 20).getname()[0])
                    break
                except Exception:
                    pass
    return _SUBFONT


def sub_filter(i, work=None, cfg=None):
    """فلتر الترجمة للمشهد i، أو سلسلة فاضية لو مفيش ترجمة أو خط."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    vtt = os.path.join(work, "%d.vtt" % i)
    if not cfg.get("subs", True) or not os.path.exists(vtt):
        return ""
    ft = sub_font()
    if not ft:
        return ""
    # ستايل واحد نضيف لكل الفيديوهات: نص أبيض بحدود رقيقة وشريط داكن خفيف
    # وراه. sub_style=yellow القديم (أصفر عريض بحدود سودا تقيلة) بقى بيستخدم
    # نفس الستايل: على الموبايل كان مش مقروء ومش شكله احترافي.
    base = ("FontSize=25,Bold=1,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H99000000,BackColour=&H99000000,"
            "BorderStyle=3,Outline=1,Shadow=0,Alignment=2,MarginV=72")
    st = "FontName=%s," % ft[1] + base
    return ",subtitles=%s:fontsdir=%s:force_style='%s'" % (vtt, ft[0], st)


# ---------- تركيب المشهد ----------

# حركة الكاميرا على الصور الثابتة (Ken Burns): زوم أو بان بسيط لكل مشهد.
# الحركة بتتغيّر مع فهرس المشهد (i % len) عشان المشاهد المتتالية تختلف،
# وثابتة لنفس الفهرس فإعادة نفس التشغيل بتطلع نفس الحركة.
KEN_BURNS = (
    ("زوم داخلي", "min(zoom+0.0012,1.30)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    ("زوم خارجي", "if(lte(on,1),1.30,max(zoom-0.0012,1.0))", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
    ("بان يمين", "1.15", "(iw-iw/zoom)*min(on/{n},1)", "ih/2-(ih/zoom/2)"),
    ("بان لفوق", "1.15", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*max(1-on/{n},0)"),
)


def ken_burns(i, frames):
    """(اسم الحركة, z, x, y) للمشهد رقم i بعدد فريمات معروف."""
    name, z, x, y = KEN_BURNS[i % len(KEN_BURNS)]
    n = str(max(1, int(frames)))
    return name, z, x.replace("{n}", n), y.replace("{n}", n)


def _overlay_chain(caps, base="b"):
    """سلسلة overlay لكيوبات الكابشن، وبترجع (الفلاتر, آخر ليبل)."""
    parts = []
    cur = base
    for n, (_png, start, end) in enumerate(caps, start=1):
        out = "o%d" % n
        parts.append("[%s][%d:v]overlay=0:0:enable='between(t,%.3f,%.3f)'[%s];"
                     % (cur, n, start, end, out))
        cur = out
    return "".join(parts), cur


def _render_from_media(work, i, d, subf, vw, vh, rate, cfg=None, force_loop=False):
    """مشهد من فيديو ستوك (لو موجود) أو من صورة بحركة Ken Burns."""
    cfg = config.CFG if cfg is None else cfg
    mp3 = os.path.join(work, "%d.mp3" % i)
    out = os.path.join(work, "%d.mp4" % i)
    src_video = os.path.join(work, "%d_src.mp4" % i)
    if os.path.exists(out) and os.path.getsize(out) > 10000:
        return out

    imgs = [p for p in (os.path.join(work, "%d.jpg" % i),
                        os.path.join(work, "%d_b.jpg" % i),
                        os.path.join(work, "%d_c.jpg" % i))
            if os.path.exists(p) and os.path.getsize(p) > 5000]
    use_video = os.path.exists(src_video) and os.path.getsize(src_video) > 10000

    if use_video:
        print("🎬 Scene %d: using stock video" % (i + 1))
        src_d = duration_or_zero(src_video)
        base = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=%d,"
                "setsar=1,format=yuv420p" % (vw, vh, vw, vh, rate))
        caps = captions.overlays(work, i, vw, vh, cfg) if cfg.get("subs", True) else []
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
        # لو الستوك أقصر من الصوت نعمل لوب، لو أطول نقص منه
        if force_loop or src_d < d:
            # force_loop: الستوك ادّعى مدة أطول من اللي بيتفك فعلاً (تنزيل مقطوع)،
            # فبنلفه بدل ما المقطع يطلع أقصر من صوته.
            cmd += ["-stream_loop", "-1", "-i", src_video]
        else:
            cmd += ["-i", src_video]
        if caps:
            for png, _s, _e in caps:
                cmd += ["-i", png]
            cmd += ["-i", mp3]
            chain, last = _overlay_chain(caps)
            fc = "[0:v]%s[b];%s" % (base, chain)
            cmd += ["-t", "%.3f" % d, "-filter_complex", fc,
                    "-map", "[%s]" % last, "-map", "%d:a:0" % (len(caps) + 1)]
        else:
            cmd += ["-i", mp3, "-t", "%.3f" % d, "-vf", base + subf,
                    "-map", "0:v:0", "-map", "1:a:0"]
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
                "-pix_fmt", "yuv420p", "-r", str(rate),
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out]
        subprocess.run(cmd, check=True)
        return out

    if imgs:
        print("🖼️ Scene %d: using image" % (i + 1))
        frames = int(d * rate) + 1
        head = ("[0:v]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
                % (vw, vh, vw, vh))
        if cfg.get("ken_burns", True):
            name, z, x, y = ken_burns(i, frames)
            print("   حركة: %s" % name)
            base = (head + "zoompan=z='%s':x='%s':y='%s':d=%d:s=%dx%d:fps=%d,"
                    "setsar=1,format=yuv420p" % (z, x, y, frames, vw, vh, rate))
        else:
            base = head + "setsar=1,format=yuv420p"
        caps = captions.overlays(work, i, vw, vh, cfg) if cfg.get("subs", True) else []
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
               "-loop", "1", "-i", imgs[0]]
        for png, _s, _e in caps:
            cmd += ["-i", png]
        cmd += ["-i", mp3, "-t", "%.3f" % d]
        if caps:
            chain, last = _overlay_chain(caps)
            cmd += ["-filter_complex", "%s[b];%s" % (base, chain),
                    "-map", "[%s]" % last,
                    "-map", "%d:a:0" % (len(caps) + 1)]
        else:
            cmd += ["-filter_complex", base + subf + "[v]", "-map", "[v]",
                    "-map", "1:a:0"]
        cmd += [
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-r", str(rate),
               "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out]
        subprocess.run(cmd, check=True)
        return out

    raise FileNotFoundError("no media for scene %d" % (i + 1))


def review_scene(i, work=None):
    """مراجعة المشهد بعد التركيب. بترجع قايمة مشاكل (فاضية = سليم)."""
    work = work or config.WORK
    out = os.path.join(work, "%d.mp4" % i)
    mp3 = os.path.join(work, "%d.mp3" % i)
    probs = []
    if not os.path.exists(out) or os.path.getsize(out) < 50000:
        return ["ملف المشهد ناقص أو صغير"]
    try:
        d = duration(out)
        exp = duration(mp3) + 0.4
    except Exception as e:
        print("Scene review skipped:", repr(e)[:80])
        return ["مقدرناش نقيس المشهد"]
    if abs(d - exp) > 0.6:
        probs.append("المدة %.1f بعيدة عن الصوت %.1f" % (d, exp))
    from autovideo.media.audio import has_audio
    if not has_audio(out):
        probs.append("مفيش صوت")
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", out, "-vf",
                            "blackdetect=d=1.0:pix_th=0.10,freezedetect=n=0.001:d=2",
                            "-an", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=300)
        blk = sum(float(x) for x in __import__("re").findall(r"black_duration:\s*([\d.]+)", r.stderr))
        frz = sum(float(x) for x in __import__("re").findall(r"freeze_duration:\s*([\d.]+)", r.stderr))
        if blk >= 1.0:
            probs.append("شاشة سودا %.1f ثانية" % blk)
        if frz > d * 0.9:
            probs.append("الصورة متجمدة")
    except Exception as e:
        print("Scene review probe skipped:", repr(e)[:80])
    return probs


def make_clip(i, work=None, cfg=None, fallback_fn=None):
    """يبني المشهد ويعيد المحاولة 3 مرات، وبيرمي لو فشل والمراجعة صارمة.

    fallback_fn(i) -> True/False اختيارية: بتتنادى في المحاولة الأخيرة لما
    المشهد يكون بفيديو ستوك مرفوض، عشان تبدله بصور. المسار الرئيسي بيوصلها.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    vw, vh = video_size(cfg)
    rate = fps(cfg)
    shot_len = float(cfg.get("shot_len", 8))
    probs = []
    for attempt in (1, 2, 3):
        if attempt == 3 and fallback_fn is not None:
            src = os.path.join(work, "%d_src.mp4" % i)
            if os.path.exists(src):
                try:
                    if fallback_fn(i):
                        os.remove(src)
                        print("Scene %d: stock video rejected, using AI shots" % (i + 1))
                except Exception as e:
                    print("AI fallback failed:", repr(e)[:80])
        try:
            os.remove(os.path.join(work, "%d.mp4" % i))
        except OSError:
            pass
        try:
            d = duration_or_zero(os.path.join(work, "%d.mp3" % i)) + 0.4
            if d < 0.5:
                raise FileNotFoundError("audio for scene %d is empty" % (i + 1))
            _render_from_media(work, i, d, sub_filter(i, work, cfg), vw, vh, rate, cfg)
            got = duration_or_zero(os.path.join(work, "%d.mp4" % i))
            if d > 0 and got + 0.05 < d:
                print("CLIP SHORT: scene %d rendered %.2fs of %.2fs - re-rendering with a looped source"
                      % (i + 1, got, d), flush=True)
                try:
                    os.remove(os.path.join(work, "%d.mp4" % i))
                except OSError:
                    pass
                _render_from_media(work, i, d, sub_filter(i, work, cfg), vw, vh, rate, cfg,
                                   force_loop=True)
                got = duration_or_zero(os.path.join(work, "%d.mp4" % i))
                if d > 0 and got + 0.05 < d:
                    raise PermanentError(
                        "المقطع %d طلع %.2fs من %.2fs حتى بعد اللف - البناء وقف"
                        % (i + 1, got, d))
        except subprocess.CalledProcessError:
            vtt = os.path.join(work, "%d.vtt" % i)
            if os.path.exists(vtt):
                print("Subtitles failed on scene", i + 1, "- retrying without")
                os.rename(vtt, vtt + ".off")
                d = duration_or_zero(os.path.join(work, "%d.mp3" % i)) + 0.4
                _render_from_media(work, i, d, "", vw, vh, rate, cfg)
            else:
                raise
        probs = review_scene(i, work)
        if not probs:
            return os.path.join(work, "%d.mp4" % i)
        print("⚠️ مراجعة المشهد %d فشلت (محاولة %d/3): %s"
              % (i + 1, attempt, "; ".join(probs)))
    if cfg.get("strict_review", True):
        raise PermanentError("المشهد %d فشل في المراجعة: %s" % (i + 1, "; ".join(probs)))
    return os.path.join(work, "%d.mp4" % i)


# ---------- المقدمة والخاتمة ----------

def normalize_clip(src, dst, cfg=None):
    """يحوّل intro/outro لنفس مواصفات المشاهد (حجم/fps/صوت ستيريو 44.1k)."""
    cfg = config.CFG if cfg is None else cfg
    vw, vh = video_size(cfg)
    rate = fps(cfg)
    from autovideo.media.audio import has_audio
    vf = ("scale=%d:%d:force_original_aspect_ratio=decrease,"
          "pad=%d:%d:(ow-iw)/2:(oh-ih)/2,fps=%d,setsar=1,format=yuv420p"
          % (vw, vh, vw, vh, rate))
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", src]
    if has_audio(src):
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", dst]
    subprocess.run(cmd, check=True)


def make_intro_outro_from_images(kind, work=None, cfg=None, image_fn=None):
    """ينشئ intro/outro من صور assets/<kind>/ أو بصورة مولّدة كاحتياطي.

    image_fn(prompt, path) -> bool اختيارية، بتوصل من media/images.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    vw, vh = video_size(cfg)
    rate = fps(cfg)
    src_dir = os.path.join(config.BASE, "assets", kind)
    imgs = []
    if os.path.isdir(src_dir):
        imgs = sorted(glob.glob(os.path.join(src_dir, "*.jpg"))
                      + glob.glob(os.path.join(src_dir, "*.png")))
    if not imgs and image_fn is not None:
        try:
            ai_img = os.path.join(work, kind + "_ai.jpg")
            prompt = "cinematic %s title screen, dark background, elegant, no text, 16:9" % kind
            if image_fn(prompt, ai_img):
                imgs = [ai_img]
                print("Created %s image from AI" % kind)
        except Exception as e:
            print("Failed to create %s AI image: %s" % (kind, e))
    if not imgs:
        return None
    out = os.path.join(work, kind + "_n.mp4")
    vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
          "zoompan=z='min(zoom+0.0015,1.5)':d=125:s=%dx%d:fps=%d,setsar=1,format=yuv420p"
          % (vw, vh, vw, vh, vw, vh, rate))
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-loop", "1", "-i", imgs[0], "-t", "3",
                        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-r", str(rate),
                        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-map", "0:v:0", "-map", "1:a:0", "-shortest", out], check=True)
        return out
    except Exception as e:
        print("Failed to create %s from image: %s" % (kind, e))
        return None


def _watermark_name():
    """اسم العلامة على الفيديو من brand.py، مش نص متثبت هنا.

    الاسم القديم كان متثبت هنا حرفيًا، فتغيير الاسم في brand.py ما كانش بيوصل
    للفيديو اللي بينشر.
    """
    try:
        from autovideo.media.brand import brand_name
        name = brand_name(config.CFG)
    except Exception:
        name = ""
    if not name:
        try:
            from autovideo.media.brand import DEFAULT_NAME as name
        except Exception:
            name = "حكايات النور"
    # drawtext بيفصل الخيارات بـ«:»، فأي «:» أو قوس في الاسم بيكسر الفلتر
    return str(name).replace("\\", "").replace(":", " ").replace("'", "")


def _watermark_filter():
    """فلتر النص على الفيديو. بيرجع None لو مفيش خط عربي على الجهاز."""
    font_file = font_path()
    if not font_file:
        print("Watermark skipped (no Arabic font on this device)")
        return None
    return ("drawtext=fontfile=%s:text='%s':"
            "fontcolor=white@0.75:fontsize=32:"
            "box=1:boxcolor=black@0.35:boxborderw=8:"
            # مسافة أمان حقيقية: ٨٪ من تحت و٨٪ من اليمين. drawtext بيقيس عرض
            # النص العربي (tw) أقل من اللي بيترسم فعلًا، فالهامش الواسع هو
            # اللي بيمنع القص على الحرف. الكابشن فوقها بـMarginV=72.
            "x=w-tw-w*0.08:y=h-th-h*0.08" % (font_file, _watermark_name()))


def _watermark_png(work, vw, vh, cfg=None):
    """PNG شفاف بالاسم لـoverlay، أو None لو تعذّر رسمه."""
    try:
        from autovideo.media import brand
        im = brand.overlay(width=vw, height=vh, cfg=cfg)
        path = os.path.join(work, "watermark.png")
        im.save(path)
        return path
    except Exception as e:
        print("Watermark overlay failed (%s) - falling back to drawtext" % e,
              flush=True)
        return None


def _run_ffmpeg(cmd, what, every=30):
    """يشغّل ffmpeg وبيرمي برسالة فيها آخر 800 حرف من stderr.

    وبيطبع نبضة كل every ثانية عشان الأمر الطويل يبان شغال مش معلّق.
    """
    t0 = time.time()
    stop = threading.Event()

    def beat():
        while not stop.wait(every):
            print("... %s still running (%.0fs)" % (what, time.time() - t0),
                  flush=True)

    th = threading.Thread(target=beat, daemon=True)
    th.start()
    try:
        try:
            r = subprocess.run(cmd, check=False, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            r = e
    finally:
        stop.set()
    dt = time.time() - t0
    if r.returncode != 0:
        tail = (r.stderr or "").strip()[-800:]
        raise RuntimeError("%s failed (ffmpeg exit %s): %s"
                           % (what, r.returncode, tail or str(cmd)))
    if (r.stderr or "").strip():
        print("ffmpeg (%s): %s" % (what, r.stderr.strip()[-500:]), flush=True)
    print("ffmpeg (%s) done in %.1fs" % (what, dt), flush=True)
    return r


def _has_video(path):
    """الملف فيه مسار صورة؟"""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", path])
        return b"video" in out
    except Exception:
        return False


def _check_part(path, idx, work):
    """فحص جزء قبل الدمج: صورة + صوت. بيرجع مسار صالح للدمج.

    الجزء اللي مالوش صوت بيتعمل له نسخة فيها صمت بنفس المدة، واللوج بيقول
    أي جزء اتصلّح وليه. الجزء اللي مالوش صورة بيوقف الدمج برسالة واضحة.
    """
    from autovideo.media.audio import has_audio
    name = os.path.basename(path)
    d = duration_or_zero(path)
    vid, aud = _has_video(path), has_audio(path)
    print("concat input %d: %s (%.2fs) video=%s audio=%s"
          % (idx, name, d, "yes" if vid else "NO", "yes" if aud else "NO"))
    if not vid:
        raise RuntimeError("concat input %d (%s) has no video stream" % (idx, name))
    if aud:
        return path
    fixed = os.path.join(work, "_audiofix_" + name)
    print("Repaired part with no audio stream: %s (%.2fs) -> added silence"
          % (name, d))
    try:
        _run_ffmpeg(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", path,
                     "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                     "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                     "-ar", "44100", "-ac", "2", fixed],
                    "audio repair of " + name)
    except RuntimeError as e:
        raise RuntimeError("cannot add audio to %s: %s" % (name, e))
    return fixed


def _wrap_lines(text, width, max_lines=3):
    """يقسّم النص لأسطر بحد أقصى width حرف، وبيرجع على الأكثر max_lines سطر."""
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= width:
            cur = (cur + " " + w).strip()
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return (lines[:max_lines] or [""])


def _ass_title(work, kind, vw, vh, title, brand, secs):
    """ملف ASS للمقدمة/الخاتمة: libass هو اللي بيشكّل العربي صح في كل نسخ ffmpeg.

    drawtext مابيشكّلش العربي قبل ffmpeg 7.1 (ومحتاج بناء بـharfbuzz)، فالنص
    هنا بيترسم عن طريق فلتر subtitles اللي بيستخدم libass زي الترجمة بالظبط.
    """
    ft = sub_font()
    if not ft:
        return None
    family = ft[1]
    tsize = int(vh * (0.082 if len(title) <= 2 else 0.070))
    bsize = int(vh * 0.036)
    ty = int(vh * 0.44)
    by = int(vh * 0.63)
    end = "0:%02d:%05.2f" % (int(secs) // 60, secs % 60)
    lines = "\\N".join(title)
    ass = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\nPlayResY: %d\n"
        "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Title,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,"
        "100,100,0,0,1,4,2,5,0,0,0,1\n"
        "Style: Brand,%s,%d,&H007AC5E8,&H007AC5E8,&H00000000,&H64000000,-1,0,0,0,"
        "100,100,0,0,1,3,2,5,0,0,0,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
        "Dialogue: 0,0:00:00.00,%s,Title,,0,0,0,,{\\an5\\pos(%d,%d)}%s\n"
        "Dialogue: 0,0:00:00.00,%s,Brand,,0,0,0,,{\\an5\\pos(%d,%d)}%s\n"
        % (vw, vh, family, tsize, family, bsize, end, vw // 2, ty, lines,
           end, vw // 2, by, brand))
    path = os.path.join(work, kind + ".ass")
    with open(path, "w", encoding="utf-8") as f:
        f.write(ass)
    return path


def frame_brightness(path, at=0.0, runner=subprocess.run):
    """متوسط إضاءة فريم واحد (0-255) - عشان نتأكد إن أول فريم مش أسود.

    يوتيوب بياخد أول فريم كغلاف لو مفيش غلاف مخصص، ففريم أسود = غلاف أسود
    ونسبة إكمال أقل. القياس ده بيمنع الرجوع للمشكلة دي من غير ما نلاحظ.
    """
    try:
        r = runner(["ffmpeg", "-nostdin", "-v", "error", "-ss", "%.3f" % at,
                    "-i", path, "-frames:v", "1", "-vf", "scale=32:18",
                    "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                   capture_output=True)
        data = bytes(getattr(r, "stdout", b"") or b"")
    except Exception:
        return None
    if len(data) < 32 * 18:
        return None
    return sum(data[:32 * 18]) / float(32 * 18)


TITLE_MIN_BRIGHT = 45.0     # أقل من كده الفريم بيتقرا أسود على الموبايل


def make_title_clip(kind, job, work=None, cfg=None, image_fn=None):
    """مقدمة/خاتمة بعنوان الفيديو واسم القناة.

    الخلفية صورة المشهد الأول (أو الأخير للخاتمة) مموّهة ومظلمة، وعليها
    النص بملف ASS عن طريق libass، وتحته اسم القناة. لو مفيش صورة بنستخدم
    خلفية داكنة، ولو مفيش خط أو عنوان بنرجع None.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    vw, vh = video_size(cfg)
    rate = fps(cfg)
    from autovideo.media.brand import brand_name
    brand = brand_name(cfg)
    n_scenes = len(job.get("scenes") or [])
    if kind == "intro":
        title = str(job.get("title") or job.get("topic") or "").strip()
        # ثانيتين بدل 3: أول كلمة تعليق تبدأ عند 0:01.5 (2.0 ناقص انتقال
        # الـ0.5)، والعنوان يفضل لوحده ثانية ونص - من غير مقدمة صامتة طويلة
        secs = float(cfg.get("intro_sec", 2.0))
        cands = [os.path.join(work, "0.jpg")]
    else:
        title = str(cfg.get("outro_text") or "اشترك في القناة").strip()
        secs = float(cfg.get("outro_sec", 2.5))
        cands = [os.path.join(work, "%d.jpg" % (n_scenes - 1))] if n_scenes else []
    cands += sorted(glob.glob(os.path.join(config.BASE, "assets", kind, "*.jpg")))
    bg = next((p for p in cands if os.path.exists(p) and os.path.getsize(p) > 5000), None)
    if not title:
        return None
    ft = sub_font()
    if not ft:
        print("No font.ttf, skipping %s text" % kind, flush=True)
        return None
    lines = _wrap_lines(title, 24)
    ass = _ass_title(work, kind, vw, vh, lines, brand, secs)
    if not ass:
        return None

    def _vf(bright, sat, box, sigma=10, with_bg=True):
        """فلتر كارت العنوان. bright/sat/box بيتغيّروا لو الفريم طلع غامق."""
        out = ""
        if with_bg:
            out = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
                   "gblur=sigma=%d," % (vw, vh, vw, vh, sigma))
        out += ("eq=brightness=%.2f:saturation=%.2f,"
                "drawbox=x=0:y=0:w=iw:h=ih:color=black@%.2f:t=fill,"
                "zoompan=z='min(zoom+0.0006,1.06)':d=%d:s=%dx%d:fps=%d,"
                "setsar=1,format=yuv420p,subtitles=%s:fontsdir=%s"
                % (bright, sat, box, int(secs * rate) + 1, vw, vh, rate, ass, ft[0]))
        return out

    out = os.path.join(work, kind + "_n.mp4")

    def _render(vf, use_bg=True, why=""):
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
        if use_bg and bg:
            cmd += ["-loop", "1", "-i", bg]
        else:
            # خلفية زاهية بدل صورة المشهد لما الصورة تطلع غامقة أوي: كارت
            # العنوان أول حاجة الناس بتشوفها، ومش منطقي يبقى أسود.
            cmd += ["-f", "lavfi",
                    "-i", "color=c=0x2a6f97:s=%dx%d:d=%.2f" % (vw, vh, secs)]
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "%.2f" % secs, "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
                "-shortest", "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-r", str(rate),
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", out]
        _run_ffmpeg(cmd, "%s clip%s" % (kind, why))

    _render(_vf(0.02, 1.12, 0.22))
    if kind == "intro":
        # أول فريم هو غلاف الفيديو الافتراضي: لازم يبان، مش أسود.
        lum = frame_brightness(out)
        if lum is not None and lum < TITLE_MIN_BRIGHT:
            print("TITLE FRAME: brightness %.0f < %.0f - إعادة الرسم أفتح"
                  % (lum, TITLE_MIN_BRIGHT), flush=True)
            _render(_vf(0.12, 1.25, 0.10, sigma=6), why=" (brighter)")
            lum = frame_brightness(out)
        if lum is not None and lum < TITLE_MIN_BRIGHT:
            print("TITLE FRAME: brightness %.0f لسه غامق - خلفية زاهية ثابتة"
                  % lum, flush=True)
            _render(_vf(0.06, 1.30, 0.10, with_bg=False), use_bg=False,
                    why=" (bright background)")
            lum = frame_brightness(out)
        print("TITLE FRAME: brightness %s (min %.0f)"
              % ("?" if lum is None else "%.0f" % lum, TITLE_MIN_BRIGHT), flush=True)
    print("Made %s clip: %s" % (kind, " / ".join(lines)), flush=True)
    return out


def _sfx_files(cfg):
    """(boom, whoosh) لو المؤثرات مفعّلة وموجودة، وإلا (None, None)."""
    if not cfg.get("sfx", False):
        return None, None
    boom = os.path.join(config.BASE, "sfx", "boom.wav")
    whoosh = os.path.join(config.BASE, "sfx", "whoosh.wav")
    if not os.path.exists(boom):
        return None, None
    return boom, (whoosh if os.path.exists(whoosh) else None)


def scene_timeline(starts, durs, intro_offset, n_scenes):
    """[(بداية, مدة)] لكل مشهد من أوقات الدمج، مع مراعاة وجود المقدمة.

    أوقات الدمج بتتحسب على الأجزاء كلها (المقدمة أول جزء لو موجودة)، فمشهد
    رقم i بيبدأ عند starts[i + intro_offset].
    """
    out = []
    for i in range(max(0, int(n_scenes or 0))):
        k = i + max(0, int(intro_offset or 0))
        if k < len(starts) and k < len(durs):
            out.append((starts[k], durs[k]))
    return out


def concat_parts(job, work=None, cfg=None, image_fn=None):
    """يدمج المشاهد (+ intro/outro) في work/final.mp4 في تمريرة ffmpeg واحدة.

    التمريرة الواحدة بتعمل كل حاجة: xfade بين المقاطع، النص على الفيديو،
    والمؤثرات وتسوية الصوت، وكمان بتكتب work/narration.m4a (صوت التعليق لوحده)
    عشان فحص ضياع التعليق يشتغل. قبل كده كان كل واحدة في أمر لوحدها، يعني
    الفيديو كان بيتعاد ترميزه مرتين والأوديو تلات مرات.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    rate = fps(cfg)
    parts = [os.path.join(work, "%d.mp4" % i) for i in range(len(job["scenes"]))]
    for name in ("intro", "outro"):
        n = None
        if cfg.get("gen_intro", True):
            n = make_title_clip(name, job, work, cfg, image_fn)
        if n is None:
            p = os.path.join(config.BASE, "%s.mp4" % name)
            if os.path.exists(p):
                n = os.path.join(work, "%s_n.mp4" % name)
                try:
                    normalize_clip(p, n, cfg)
                except Exception as e:
                    print(name, "skipped (normalize failed):", repr(e)[:80], flush=True)
                    n = None
            else:
                n = make_intro_outro_from_images(name, work, cfg, image_fn)
                if n:
                    print("Created %s from images" % name, flush=True)
        if n:
            if name == "intro":
                parts.insert(0, n)
                job["intro_d"] = duration_or_zero(n)
            else:
                parts.append(n)

    # أي جزء بدون مسار صوت بيكسر سلسلة xfade برسالة "matches no streams"
    parts = [_check_part(p, i, work) for i, p in enumerate(parts)]
    if not parts:
        raise RuntimeError("nothing to concat: no scenes and no intro/outro")

    out = os.path.join(work, "final.mp4")
    narr = os.path.join(work, "narration.m4a")
    # cfg["watermark"]=false بيشيل الرسمة نفسها مش الفحص بس.
    # الاسم بيترسم PNG بـPIL (بيشكّل العربي) وبيتعمل overlay، وdrawtext
    # بيفضل احتياطي بس لو الرسم فشل.
    wm_png = None
    wm = None
    if cfg.get("watermark", True):
        _vw, _vh = video_size(cfg)
        wm_png = _watermark_png(work, _vw, _vh, cfg)
        if wm_png is None:
            wm = _watermark_filter()
    # Background music is disabled. Keep only narration and optional SFX.
    boom, whoosh = _sfx_files(cfg)

    inputs = []
    idx = 0
    for p in parts:
        inputs.extend(["-i", p])
        idx += 1
    wm_idx = None
    if wm_png:
        wm_idx = idx
        idx += 1
        inputs += ["-i", wm_png]
    boom_idx = whoosh_idx = None
    if boom:
        boom_idx = idx
        idx += 1
        inputs += ["-i", boom]
        if whoosh:
            whoosh_idx = idx
            inputs += ["-i", whoosh]

    filter_parts = []
    durs = [duration(p) for p in parts]
    for i in range(len(parts)):
        filter_parts.append("[%d:v]setpts=PTS-STARTPTS[v%d];" % (i, i))
        # apad بيطوّل صوت الجزء لمدة الفيديو بتاعه: من غير كده سلسلة الصوت
        # بتقصر 0.4 ثانية لكل جزء (طول الصمت اللي make_clip بيضيفه للفيديو)،
        # والتعليق بيخلص قبل الفيديو والذيل بيتقاس ساكت.
        filter_parts.append("[%d:a]asetpts=PTS-STARTPTS,apad=whole_dur=%.3f[a%d];"
                            % (i, durs[i], i))

    curr_v, curr_a, curr_dur = "v0", "a0", durs[0]
    fade_dur = 0.5
    transitions = ["fade", "smoothleft", "smoothright", "circleopen",
                   "fadeblack", "slideup", "slidedown", "wipeleft"]
    starts = [0.0]
    for i in range(1, len(parts)):
        next_v, next_a = "vx%d" % i, "ax%d" % i
        offset = curr_dur - fade_dur
        starts.append(offset)
        trans = random.choice(transitions)
        filter_parts.append("[%s][v%d]xfade=transition=%s:duration=%s:offset=%.2f[%s];"
                            % (curr_v, i, trans, fade_dur, offset, next_v))
        filter_parts.append("[%s][a%d]acrossfade=d=%s[%s];"
                            % (curr_a, i, fade_dur, next_a))
        curr_v, curr_a = next_v, next_a
        curr_dur = curr_dur + durs[i] - fade_dur

    # أوقات بداية كل مشهد في الفيديو النهائي، محسوبة من الدمج نفسه
    # (بتفرق عن جمع المدد لأن كل انتقال بياكل 0.5 ثانية) - بقت بتستخدمها
    # فحص الصوت في silent_scenes، ومحدش يحتاج يجمع المدد بإيده.
    # المقدمة لو موجودة بتبقى أول جزء، فأوقات المشاهد بتبدأ بعدها (كانت
    # بتتاخد من أول القايمة فبتزحزح مشهد لكل مشهد)
    intro_offset = 1 if job.get("intro_d") else 0
    n_scenes = len(job.get("scenes") or [])
    timeline = scene_timeline(starts, durs, intro_offset, n_scenes)
    job["scene_starts"] = [st for st, _d in timeline]
    for i, (st, dd) in enumerate(timeline):
        print("SCENE %d: starts %.1fs, %.1fs long" % (i + 1, st, dd), flush=True)

    vlabel = curr_v
    if wm_idx is not None:
        filter_parts.append("[%s][%d:v]overlay=0:0:format=auto[vout];"
                            % (curr_v, wm_idx))
        vlabel = "vout"
    elif wm:
        filter_parts.append("[%s]%s[vout];" % (curr_v, wm))
        vlabel = "vout"

    # الصوت: التعليق لوحده في ملف منفصل، وبعده المؤثرات
    a = curr_a
    filter_parts.append("[%s]asplit=2[narr][am];" % a)
    a = "am"
    if boom_idx is not None:
        scenes = sorted(glob.glob(os.path.join(work, "[0-9]*.mp4")),
                        key=lambda x: int(os.path.basename(x).split(".")[0])
                        if os.path.basename(x).split(".")[0].isdigit() else 9999)
        t, delays, sdurs = 0.0, [], []
        for sc in scenes:
            delays.append(t)
            d = duration(sc)
            sdurs.append(d)
            t += d
        vol = float(cfg.get("sfx_vol", 0.55))
        mixes = []
        for i, dly in enumerate(delays):
            filter_parts.append("[%d:a]adelay=%d|%d,volume=%s[b%d];"
                                % (boom_idx, int(dly * 1000), int(dly * 1000), vol, i))
            mixes.append("[b%d]" % i)
            if whoosh_idx is not None and i < len(scenes) - 1:
                w_time = dly + sdurs[i] - 1.0
                if w_time > 0:
                    filter_parts.append("[%d:a]adelay=%d|%d,volume=%s[w%d];"
                                        % (whoosh_idx, int(w_time * 1000),
                                           int(w_time * 1000), vol * 0.8, i))
                    mixes.append("[w%d]" % i)
        if mixes:
            filter_parts.append("%samix=inputs=%d:duration=longest:normalize=0[sfx_all];"
                                % ("".join(mixes), len(mixes)))
            filter_parts.append("[%s][sfx_all]amix=inputs=2:duration=first:normalize=0[asfx];" % a)
            a = "asfx"
    if cfg.get("loudnorm", True):
        filter_parts.append("[%s]loudnorm=I=-16:TP=-1.5:LRA=11[aout];" % a)
    else:
        filter_parts.append("[%s]anull[aout];" % a)

    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"] + inputs
    cmd += ["-filter_complex", "".join(filter_parts).rstrip(";"),
            "-map", "[%s]" % vlabel, "-map", "[aout]",
            "-r", str(rate), "-c:v", "libx264", "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", out,
            "-map", "[narr]", "-c:a", "aac", "-b:a", "128k",
            "-ar", "44100", "-ac", "2", narr]
    _run_ffmpeg(cmd, "concat (%d parts)" % len(parts))
    try:
        _diag_audio_lengths(parts, out, narr)
    except Exception as e:
        print("NARR DIAG failed:", repr(e)[:120], flush=True)
    if wm:
        print("Watermark drawn in the same pass", flush=True)
    if boom_idx is not None:
        print("SFX added (booms + whoosh)", flush=True)
    if cfg.get("loudnorm", True):
        print("Loudness normalized + faststart", flush=True)
    return out


# ---------- الصوت النهائي ----------

def add_music(path, work=None, cfg=None):
    """Compatibility no-op: background music is disabled for all videos."""
    print("Background music disabled", flush=True)


def add_sfx(path, work=None, cfg=None):
    """نغمة عند بداية كل مشهد + whoosh عند الانتقال."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("sfx", False):
        return
    boom = os.path.join(config.BASE, "sfx", "boom.wav")
    whoosh = os.path.join(config.BASE, "sfx", "whoosh.wav")
    if not os.path.exists(boom):
        return
    scenes = sorted(glob.glob(os.path.join(work, "[0-9]*.mp4")),
                    key=lambda x: int(os.path.basename(x).split(".")[0])
                    if os.path.basename(x).split(".")[0].isdigit() else 9999)
    if not scenes:
        return
    t, delays, durs = 0.0, [], []
    for sc in scenes:
        delays.append(t)
        d = duration(sc)
        durs.append(d)
        t += d
    vol = float(cfg.get("sfx_vol", 0.55))
    inputs = ["-i", path, "-i", boom]
    has_whoosh = os.path.exists(whoosh)
    if has_whoosh:
        inputs.extend(["-i", whoosh])
    filter_parts, sfx_mixes = [], []
    for i, dly in enumerate(delays):
        filter_parts.append("[1:a]adelay=%d|%d,volume=%s[b%d];"
                            % (int(dly * 1000), int(dly * 1000), vol, i))
        sfx_mixes.append("[b%d]" % i)
        if has_whoosh and i < len(scenes) - 1:
            w_time = dly + durs[i] - 1.0
            if w_time > 0:
                filter_parts.append("[2:a]adelay=%d|%d,volume=%s[w%d];"
                                    % (int(w_time * 1000), int(w_time * 1000), vol * 0.8, i))
                sfx_mixes.append("[w%d]" % i)
    if not sfx_mixes:
        return
    filter_parts.append("%samix=inputs=%d:duration=longest:normalize=0[sfx_all];"
                        % ("".join(sfx_mixes), len(sfx_mixes)))
    filter_parts.append("[0:a][sfx_all]amix=inputs=2:duration=first:normalize=0[a]")
    tmp = os.path.join(work, "final_sfx.mp4")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error"] + inputs
                       + ["-filter_complex", "".join(filter_parts),
                          "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                          "-c:a", "aac", "-b:a", "192k", "-shortest", tmp], check=True)
        os.replace(tmp, path)
        print("SFX added (booms + whoosh)")
    except Exception as e:
        print("SFX failed, keeping original:", repr(e)[:80])
        if os.path.exists(tmp):
            os.remove(tmp)


def finalize_audio(path, work=None, cfg=None):
    """يضبط مستوى الصوت النهائي ويحط faststart. لو فشل يسيب الفيديو زي ما هو."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("loudnorm", True):
        return
    tmp = os.path.join(work, "final_ln.mp4")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", path,
                        "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                        "-movflags", "+faststart", tmp], check=True)
        os.replace(tmp, path)
        print("Loudness normalized + faststart")
    except Exception as e:
        print("Loudnorm failed, keeping original:", repr(e)[:80])
        if os.path.exists(tmp):
            os.remove(tmp)


def concat(job, work=None, cfg=None, image_fn=None):
    """الدمج الكامل: مقاطع، فحص صوت التعليق، مؤثرات، وتسوية الصوت."""
    from autovideo.media.audio import silent_scenes
    work = work or config.WORK
    out = concat_parts(job, work, cfg, image_fn)
    # صوت التعليق بس (من غير مؤثرات) هو اللي بيتقاس هنا
    narr = os.path.join(work, "narration.m4a")
    bad = silent_scenes(narr if os.path.exists(narr) else out, job, work)
    if bad:
        raise PermanentError("صوت التعليق ضايع في الفيديو النهائي عند المشاهد: "
                             + ", ".join(str(i + 1) for i in bad))
    return out


def check_video(path, job=None, work=None):
    """فحص نهائي: موجود، فيه صورة وصوت، طويل بما يكفي، وبيفك من غير أخطاء."""
    work = work or config.WORK
    if not os.path.exists(path) or os.path.getsize(path) < 100000:
        raise ValueError("final video missing or too small")
    out = subprocess.check_output(["ffprobe", "-v", "error",
                                   "-show_entries", "stream=codec_type",
                                   "-of", "csv=p=0", path]).decode().split()
    if "video" not in out or "audio" not in out:
        raise ValueError("final video lacks video or audio stream: " + ",".join(out))
    d = duration(path)
    if job:
        exp = 0.0
        for i in range(len(job["scenes"])):
            try:
                exp += duration(os.path.join(work, "%d.mp4" % i))
            except Exception:
                pass
        if exp and d < exp * 0.9:
            raise ValueError("final video shorter than scenes: %.1fs vs %.1fs" % (d, exp))
    chk = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
                          "-i", path, "-f", "null", "-"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800)
    err = chk.stderr.decode("utf-8", "replace").strip()
    if chk.returncode != 0 or err:
        raise ValueError("final video failed decode check: " + err[:200])
    print("Video verified: %.1f seconds" % d)
