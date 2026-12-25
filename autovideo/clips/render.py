"""تنفيذ المقاطع: قص من الفيديو النهائي، وتكبير الإطار لعمودي، وإعادة حرق الترجمة.

الملف ده هو الجزء اللي بيلمس ffmpeg. الاختيار كله في select.py، والخط الزمني
في timeline.py، فالاختبارات بتشتغل من غير ffmpeg.

قرارات مقصودة:
- القص من الفيديو النهائي نفسه (بموسيقاه ومؤثراته) مش من مشاهد خام، فالمقطع
  بيطلع بنفس صوت الفيديو اللي اتنشر.
- الإطار العمودي بالقص مش بالحواف السودة: بنكبّر لحد ما يغطي 1080×1920 وبعدين
  بنقص النص، فالنتيجة مليانة الصورة.
- الفيديو النهائي فيه ترجمة محروقة صغيرة تحت، فبنشيل شريطها من تحت المصدر
  (clip_crop_bottom_pct) وبنحرق ترجمة جديدة كبيرة على مقاس الإطار.
- العلامة المائية بتترسم تاني فوق يمين، لأن الشريط اللي تحت اتقص.
"""
import os
import subprocess

from autovideo import config
from autovideo.clips.config import from_config
from autovideo.clips.select import choose_clips
from autovideo.clips.timeline import timeline_from_job

CLIP_DIR = "clips"


def _duration_or_zero(path):
    from autovideo.media.video import duration_or_zero
    return duration_or_zero(path)


def _esc(path):
    """مسار جوه فلتر ffmpeg: النقطتين والاقتباس والشرطة العكسية بيتلغبطوا."""
    return (str(path).replace("\\", "\\\\").replace(":", "\\:")
            .replace("'", "\\'").replace(",", "\\,"))


def _esc_text(text):
    """نص جوه drawtext: نفس الإسكيب، وكمان % و[ ] اللي ليها معنى في الفلتر."""
    t = (text or "").replace("\\", "\\\\").replace(":", "\\:")
    t = t.replace("'", "").replace("%", "\\%").replace("[", "").replace("]", "")
    return t


def _font():
    """(مجلد الخط، اسم العائلة، ملف الخط) أو None لو مفيش خط عربي."""
    import glob
    files = []
    base = os.path.join(config.BASE, "font.ttf")
    if os.path.exists(base):
        files.append(base)
    files += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    files += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    if not files:
        return None
    family = None
    try:
        from autovideo.media.video import sub_font
        ft = sub_font()
        if ft:
            family = ft[1]
    except Exception:
        family = None
    return (os.path.dirname(files[0]), family, files[0])


def _ass_time(seconds):
    """وقت ASS: H:MM:SS.cc (سنتيمتر من الثانية)."""
    cs = int(round(max(0.0, float(seconds)) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)


def _ass_text(text):
    """نص ASS: الأقواس والشرطة العكسية ليها معنى في الفورمات."""
    return (text or "").replace("\\", " ").replace("{", "(").replace("}", ")").strip()


def _ass_header(cc, family):
    """ملف ASS بإطار 1080×1920 صريح.

    ليه ASS مش VTT: libass بيفترض دقة سكريبت صغيرة لملفات VTT، فـMarginV=420
    بتطلع بره الشاشة على 1920. لما بنكتب PlayRes بنفس مقاس الإطار، كل الأرقام
    (المقاس والمسافة من تحت) بتتقاس بالبكسل اللي إحنا شايفينه.
    """
    return "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: %d" % cc.width,
        "PlayResY: %d" % cc.height,
        # 0 = لف ذكي عند الهوامش: لو السطر أطول من الإطار، libass بيلفّه
        # بدل ما يتقص من الجناب.
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        # Bold=-1 (مفعّل)، BorderStyle=1 (حد + ظل)، Alignment=2 (تحت في النص)
        "Style: Clip,%s,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,4,2,%d,70,70,%d,1"
        % (family, cc.caption_font_size, cc.caption_alignment, cc.caption_margin_v),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])


def _wrap(text, max_words):
    words = (text or "").split()
    return [" ".join(words[k:k + max_words]) for k in range(0, len(words), max_words)]


def write_ass(path, plan, cc, family="Arial"):
    """ملف ترجمة للمقطع، أوقاته من صفر، وأسطره قصيرة على مقاس الإطار."""
    lines = [_ass_header(cc, family)]
    for cue in plan.cues:
        start = max(0.0, cue.start - plan.start)
        end = max(start + 0.2, cue.end - plan.start)
        chunks = _wrap(cue.text, cc.caption_words)
        if not chunks:
            continue
        span = (end - start) / len(chunks)
        for k, chunk in enumerate(chunks):
            cs = start + k * span
            ce = start + (k + 1) * span if k < len(chunks) - 1 else end
            lines.append("Dialogue: 0,%s,%s,Clip,,0,0,0,,%s"
                         % (_ass_time(cs), _ass_time(ce), _ass_text(chunk)))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def filter_chain(cc, ass_path=None, font=None, brand=None):
    """سلسلة فلاتر المقطع: قص الشريط القديم، تكبير عمودي، ترجمة، علامة."""
    parts = []
    if 0.0 < cc.crop_bottom_pct < 0.5:
        # trunc لعدد زوجي: أبعاد فردية بتكسر libx264
        parts.append("crop=iw:trunc(ih*%.4f/2)*2:0:0" % (1.0 - cc.crop_bottom_pct))
    parts.append("scale=%d:%d:force_original_aspect_ratio=increase" % (cc.width, cc.height))
    parts.append("crop=%d:%d:(iw-%d)/2:(ih-%d)/2" % (cc.width, cc.height, cc.width, cc.height))
    parts.append("setsar=1")
    if ass_path and font and font[1]:
        parts.append("subtitles=%s:fontsdir=%s" % (_esc(ass_path), _esc(font[0])))
    if cc.watermark and font and brand:
        size = max(24, int(cc.caption_font_size * 0.55))
        parts.append(
            "drawtext=fontfile=%s:text='%s':fontcolor=white@0.7:fontsize=%d:"
            "box=1:boxcolor=black@0.4:boxborderw=10:x=w-tw-28:y=72"
            % (_esc(font[2]), _esc_text(brand), size))
    return ",".join(parts)


def render_clip(plan, final_path, work, cc, index, cfg=None, run=None, log=print):
    """مقطع واحد → work/clips/clip_NN.mp4. بيرمي لو ffmpeg فشل أو الناتج بايظ."""
    run = run or subprocess.run
    cfg = config.CFG if cfg is None else cfg
    out_dir = os.path.join(work, CLIP_DIR)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "clip_%02d.mp4" % index)
    font = _font()
    ass = write_ass(os.path.join(out_dir, "clip_%02d.ass" % index), plan, cc,
                    (font[1] if font and font[1] else "Arial"))
    brand = None
    try:
        from autovideo.media.brand import brand_name
        brand = brand_name(cfg)
    except Exception:
        brand = cfg.get("brand_name") or "حكايات النور"
    chain = filter_chain(cc, ass if (font and font[1]) else None, font, brand)

    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
           "-ss", "%.3f" % plan.start, "-t", "%.3f" % plan.seconds,
           "-i", final_path, "-vf", chain,
           "-c:v", "libx264", "-preset", cc.preset, "-crf", str(cc.crf),
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-ar", "44100", "-ac", "2", "-movflags", "+faststart", out]
    r = run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed for clip %d: %s"
                           % (index, str(getattr(r, "stderr", ""))[-300:]))
    if not os.path.isfile(out) or os.path.getsize(out) < 10000:
        raise RuntimeError("clip %d came out empty" % index)
    got = _duration_or_zero(out)
    if got and abs(got - plan.seconds) > 1.0:
        raise RuntimeError("clip %d is %.1fs, expected %.1fs"
                           % (index, got, plan.seconds))
    log("CLIP %d: %s (%.1fs, %dx%d)" % (index, os.path.basename(out), got,
                                        cc.width, cc.height))
    return out


def reel_clip(job, limit):
    """أقوى مقطع جاهز طوله في حدود الحد، وإلا None.

    إنستجرام بيرفض أي فيديو أطول من حده، فبنبعت المقطع بدل ما نتخطى المنصة.
    """
    for entry in (job or {}).get("clips") or []:
        try:
            path = str(entry.get("path") or "")
            secs = float(entry.get("seconds") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if not path or not os.path.isfile(path):
            continue
        if 0 < secs <= float(limit):
            return {"path": path, "seconds": secs}
    return None


def build(job, work, final_path, cfg=None, run=None, duration_fn=None, log=print):
    """يعمل المقاطع ويسجّلها في job["clips"]، ويرجّع القايمة.

    الفشل في مقطع واحد مايضيّعش الباقي؛ وفشل المرحلة كلها بيرمي للكالي
    (اللي بيلقطه ويقول إن مافيش مقاطع - الفيديو نفسه مش متأثر).
    """
    cfg = config.CFG if cfg is None else cfg
    cc = from_config(cfg)
    duration_fn = duration_fn or _duration_or_zero
    total = duration_fn(final_path)
    if not total:
        raise RuntimeError("duration unknown for %s" % final_path)
    stats = {}
    sentences = timeline_from_job(job, work, duration_fn, stats=stats)
    log("CLIPS: timeline from %s - %d scene(s), %d start(s), %d vtt file(s), "
        "%d cue(s), %d sentence(s)"
        % (stats.get("source") or "?", stats.get("scenes", 0),
           stats.get("starts", 0), stats.get("vtt_files", 0),
           stats.get("cues", 0), len(sentences)))
    sel = choose_clips(sentences, cc, total_seconds=total)
    log("CLIPS: %d sentences, %d candidates, %d chosen (%s)"
        % (len(sentences), sel.considered, len(sel.clips), sel.why_not()))
    entries = []
    for k, plan in enumerate(sel.clips, 1):
        log("CLIP %d: %.1f-%.1fs hook=\"%s\" score %.2f - %s"
            % (k, plan.start, plan.end, plan.hook[:60], plan.score,
               "; ".join(plan.reasons)))
        try:
            path = render_clip(plan, final_path, work, cc, k, cfg, run=run, log=log)
        except Exception as e:
            log("CLIP %d: failed - %r" % (k, e))
            continue
        entries.append({
            "path": path,
            "seconds": round(plan.seconds, 2),
            "start": round(plan.start, 2),
            "end": round(plan.end, 2),
            "hook": plan.hook,
            "text": plan.text,
            "score": round(plan.score, 2),
            "scenes": [int(plan.scene_span[0]) + 1, int(plan.scene_span[1]) + 1],
            "profile": "vertical",
        })
    job["clips"] = entries
    job["clips_done"] = True
    if entries:
        log("CLIPS: %d ready in %s" % (len(entries), os.path.join(work, CLIP_DIR)))
    else:
        log("CLIPS: none (%s)" % sel.why_not())
    return entries
