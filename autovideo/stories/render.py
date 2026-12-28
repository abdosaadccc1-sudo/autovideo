"""رندر الحلقة: Chromium بيشغّل scene.html، وكل فريم بيتاخد screenshot ويدخل
على ffmpeg كـimage2pipe، وبعدين صوت كل سطر بيتلزق على الجزء بتاعه.

نفس طريقة Claude في samples/ep01/build.py، بس بموديول مستقل: نفس المقاس
العمودي 1080×1920، ونفس عدد الفريمات لكل سطر (مدة صوته + فاصل).
"""
import json
import os
import pathlib
import subprocess
import time
import urllib.parse

FPS = 24
GAP = 0.35


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.strip() or 0)


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + [str(a) for a in args], check=True)


def font_path():
    """الخط المضموم في الريبو أولاً، وبعده خط النظام."""
    here = pathlib.Path(__file__).resolve()
    base = here.parents[2]
    for cand in (os.environ.get("STORIES_FONT"),
                 base / "Amiri-Regular.ttf",
                 base / "fonts" / "Amiri-Regular.ttf",
                 pathlib.Path("/usr/share/fonts/truetype/fonts-hosny-amiri/Amiri-Regular.ttf")):
        if cand and pathlib.Path(cand).exists():
            return pathlib.Path(cand).resolve()
    return None


def gsap_path():
    """GSAP مضموم في الريبو (النواة المجانية) وبيتحمّل من ملف محلي."""
    base = pathlib.Path(__file__).resolve().parents[2]
    for cand in (os.environ.get("STORIES_GSAP"), base / "gsap.min.js",
                 base / "gsap-3.13.0.min.js"):
        if cand and pathlib.Path(cand).exists():
            return pathlib.Path(cand).resolve()
    return None


def scene_uri(font=None, draft=True, gsap=None):
    uri = pathlib.Path(__file__).with_name("scene.html").resolve().as_uri()
    q = []
    if font:
        q.append("font=" + urllib.parse.quote(pathlib.Path(font).resolve().as_uri()))
    if not draft:
        q.append("draft=0")
    if gsap:
        q.append("gsap=" + urllib.parse.quote(pathlib.Path(gsap).resolve().as_uri()))
    return uri + ("?" + "&".join(q) if q else "")


def _frames_for(sec, fps, gap):
    return max(1, int(round((float(sec) + float(gap)) * float(fps))))


def render(doc, audio, out, work, fps=FPS, gap=GAP, budget=None, log=print, specs=None,
           draft=True):
    """audio: [[(mp3, seconds), ...], ...] بنفس ترتيب doc.sections."""
    from playwright.sync_api import sync_playwright
    out = pathlib.Path(out)
    parts = pathlib.Path(work) / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    font = font_path()
    started = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(scene_uri(font, draft, gsap_path()))
        page.evaluate("document.fonts.ready")
        try:
            page.wait_for_function("() => !!window.gsap", timeout=15000)
            log("RENDER: GSAP محمّل من %s" % (gsap_path() or "(none)"))
        except Exception:
            log("RENDER: GSAP لم يتحمّل - النص بيظهر من غير GSAP")
        log("RENDER: font=%s fps=%d gap=%.2f draft=%s" % (font or "(page default)", fps, gap, draft))
        specs = specs or [None] * len(doc.sections)
        for s, ((head, lines), row) in enumerate(zip(doc.sections, audio), 1):
            spec = specs[s - 1] if s - 1 < len(specs) else None
            per_line = isinstance(spec, (list, tuple))
            part = parts / ("%02d.mp4" % s)
            if part.exists() and part.stat().st_size > 10000:
                log("RENDER: part %d موجود (%d بايت) - بيتخطى" % (s, part.stat().st_size))
                continue
            frames = [_frames_for(d["seconds"], fps, gap) for d in row]
            total = sum(frames)
            if budget and (time.time() - started) > float(budget):
                raise SystemExit("RENDER: الوقت خلص عند الجزء %d - شغّل تاني وهو يكمل" % s)
            t0 = time.time()
            enc = subprocess.Popen(
                ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe",
                 "-framerate", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "22",
                 "-pix_fmt", "yuv420p", str(parts / "_v.mp4")],
                stdin=subprocess.PIPE)
            done = 0
            try:
                for j, (entry, n, line) in enumerate(zip(row, frames, lines)):
                    spec_j = (spec[j] if per_line and j < len(spec) else spec)
                    for i in range(n):
                        page.evaluate("draw(%d, %s, %r, %r, %r, %s, %s)" % (
                            s, json.dumps(line), (done + i) / float(total),
                            i / float(fps), (done + i) / float(fps),
                            json.dumps(spec_j), json.dumps(entry.get("words") or [])))
                        enc.stdin.write(page.screenshot(type="jpeg", quality=88))
                    done += n
                    if done % 240 == 0:
                        log("RENDER part %d: %d/%d فريم (%.0fs)" % (s, done, total, time.time() - t0))
            finally:
                enc.stdin.close()
                rc = enc.wait()
            if rc != 0:
                raise SystemExit("RENDER: ffmpeg فشل في الجزء %d (exit %d)" % (s, rc))
            _mux(parts / "_v.mp4", row, frames, fps, part)
            (parts / "_v.mp4").unlink()
            log("RENDER part %d: %.1fs فيديو في %.0fs (%.1f×)" % (
                s, total / float(fps), time.time() - t0,
                (total / float(fps)) / max(0.1, time.time() - t0)))
        browser.close()
    listing = parts / "list.txt"
    listing.write_text("".join("file '%s'\n" % ("%02d.mp4" % s) for s in range(1, len(doc.sections) + 1)),
                       encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    ff("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy", "-movflags", "+faststart", out)
    log("RENDER: %s (%.1f ثانية، %.1f ميجا) في %.0fs" % (
        out, duration(out), out.stat().st_size / 1048576.0, time.time() - started))
    return out


# تقييم المشاهد للإطار الأفقي: أشكال صغيرة على مساحة واسعة بتطلع أحسن من
# صخرة قريبة أو باب بيت. الأعلى هو اللي بيتحط غلاف.
COVER_SCORE = {"herd": 5, "water": 5, "walk": 4, "light": 4, "crowd": 3, "market": 3,
               "gather": 2, "door": 2, "night": 2, "mountain": 1, "cave": 1}


def cover_section(doc):
    """أقوى مشهد للغلاف (مشي/مال/ماء/نور...)، وأول قسم عند التعادل."""
    from autovideo.stories import compose
    best, best_score = 1, -1
    for i, beat in enumerate(compose.beats_for(doc), 1):
        score = COVER_SCORE.get(beat, 2)
        if score > best_score:
            best, best_score = i, score
    return best


def render_cover(doc, specs, out, work, section=None, at=0.5, y0=1150, log=print, variant=1):
    """غلاف أفقي 1280×720 من مشهد قسم معيّن، من غير أي نص.

    نفس scene.html ونفس عناصر المشهد، بس بفيوبورت أفقي وبشريط محدد من اللوحة
    العمودية (viewBox)، والنص والشعار والعلامة بيتشالوا. المخرج صورة واحدة
    جاهزة لمولّد الغلاف اللي بيضيف الشريط والعنوان.
    """
    from playwright.sync_api import sync_playwright
    rows = list(doc.sections)
    if not rows:
        raise SystemExit("COVER: مفيش أقسام")
    if section in (None, "", "auto"):
        section = cover_section(doc)
    s = max(1, min(int(section), len(rows)))
    head, lines = rows[s - 1]
    spec = specs[s - 1] if specs and len(specs) >= s else None
    line = lines[0] if lines else ""
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(scene_uri(font_path(), False, gsap_path()) + "&cover=%d&cv=%d" % (int(y0), int(variant)))
        page.evaluate("document.fonts.ready")
        try:
            page.wait_for_function("() => !!window.gsap", timeout=15000)
        except Exception:
            log("COVER: GSAP مش متحمّل - مش مشكلة للصورة")
        # lt=0.6 عشان حركة الدخول تخلص (window.ENTR.v=1) والمشهد يطلع كامل مش شفاف
        page.evaluate("draw(%d, %s, %r, %r, %r, %s, %s)" % (
            s, json.dumps(line), float(at), 0.6, 0.6, json.dumps(spec), json.dumps([])))
        out.write_bytes(page.screenshot(type="jpeg", quality=92))
        browser.close()
    log("COVER: %s (%s، القسم %d، %.0f بايت)" % (out, head, s, out.stat().st_size))
    return out


def _mux(video, row, frames, fps, out):
    """صوت كل سطر: apad + atrim على عدد فريمات السطر، وبعدين concat."""
    args = ["-i", str(video)]
    chain = ""
    for k, (entry, n) in enumerate(zip(row, frames)):
        args += ["-i", str(entry["mp3"])]
        chain += "[%d:a]apad,atrim=0:%.6f,asetpts=N/SR/TB[a%d];" % (k + 1, n / float(fps), k)
    if len(row) == 1:
        flt = chain + "[a0]anull[a]"
    else:
        flt = chain + "".join("[a%d]" % k for k in range(len(row))) + \
            "concat=n=%d:v=0:a=1[a]" % len(row)
    ff(*args, "-filter_complex", flt, "-map", "0:v", "-map", "[a]",
       "-c:v", "copy", "-c:a", "aac", "-ar", "48000", str(out))
