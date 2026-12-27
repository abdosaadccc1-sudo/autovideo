"""رندر حلقة «حكايات النور» سطر-سطر مع إمكانية الإكمال بعد أي انقطاع.

نفس حركة autovideo.stories.render بالحرف (نفس draw() بنفس القيم)، بس التقطيع
على مستوى السطر بدل القسم: كل سطر بيطلع ملف mp4 صغير، والأمر يتكرر ويكمّل.
في الآخر بيتجمّع: سطور -> أقسام (بصوت القسم زي render._mux) -> الفيديو الكامل.

    python3 tools/stories_render_lines.py --script ... --out ... --work ... --budget 85
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time

from autovideo import config
from autovideo.stories import compose, render as render_mod, scriptdoc
from autovideo.stories.episode import _silent_mp3
from tools import stories_build


class _WithSections(object):
    def __init__(self, sections):
        self.sections = sections


def plan_for(doc, audio, specs, fps, gap):
    rows = []
    for s, ((head, lines), row, spec) in enumerate(zip(doc.sections, audio, specs), 1):
        frames = [render_mod._frames_for(d["seconds"], fps, gap) for d in row]
        rows.append({"s": s, "lines": lines, "row": row, "spec": spec,
                     "frames": frames, "total": sum(frames)})
    return rows


def assemble(rows, chunks, parts, out, fps):
    parts.mkdir(parents=True, exist_ok=True)
    for r in rows:
        s = r["s"]
        lst = chunks / ("sec_%02d.txt" % s)
        lst.write_text("".join("file '%s'\n" % (chunks / ("%02d_%02d.mp4" % (s, j + 1))).resolve()
                               for j in range(len(r["row"]))), encoding="utf-8")
        vid = parts / ("%02d_v.mp4" % s)
        render_mod.ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid)
        render_mod._mux(vid, r["row"], r["frames"], fps, parts / ("%02d.mp4" % s))
        vid.unlink()
    listing = parts / "list.txt"
    listing.write_text("".join("file '%s'\n" % ("%02d.mp4" % r["s"]) for r in rows), encoding="utf-8")
    pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
    render_mod.ff("-f", "concat", "-safe", "0", "-i", listing, "-c", "copy",
                  "-movflags", "+faststart", out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--fps", type=int, default=render_mod.FPS)
    ap.add_argument("--gap", type=float, default=render_mod.GAP)
    ap.add_argument("--title-card", action="store_true")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--budget", type=float, default=None)
    ap.add_argument("--assemble-only", action="store_true")
    a = ap.parse_args()

    doc = scriptdoc.parse(pathlib.Path(a.script).read_text(encoding="utf-8"))
    work = pathlib.Path(a.work)
    audio = stories_build.audio_for(doc, work, config.CFG, log=print)
    specs = compose.specs_for(doc)
    if a.title_card and doc.title:
        secs = 2.6
        mp3 = _silent_mp3(work / "title.mp3", secs)
        first_bg = (specs[0] or {}).get("bg", "dawn") if specs else "dawn"
        audio = [[{"mp3": mp3, "seconds": secs, "words": [], "sync": "silent"}]] + audio
        specs = [{"title": doc.title, "bg": first_bg, "cast": []}] + specs
        doc = _WithSections([("0. العنوان", [doc.title])] + doc.sections)

    rows = plan_for(doc, audio, specs, a.fps, a.gap)
    chunks = work / "chunks"
    chunks.mkdir(parents=True, exist_ok=True)
    parts = work / "parts"

    def all_done():
        return all((chunks / ("%02d_%02d.mp4" % (r["s"], j + 1))).exists()
                   and (chunks / ("%02d_%02d.mp4" % (r["s"], j + 1))).stat().st_size > 10000
                   for r in rows for j in range(len(r["row"])))

    if a.assemble_only or all_done():
        print("ASSEMBLE: كل السطور موجودة", flush=True)
        out = assemble(rows, chunks, parts, a.out, a.fps)
        print("OUT: %s | %.1f ثانية | %.1f ميجا"
              % (out, render_mod.duration(out), pathlib.Path(out).stat().st_size / 1048576.0), flush=True)
        return

    from playwright.sync_api import sync_playwright
    started = time.time()
    done_frames = 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto(render_mod.scene_uri(render_mod.font_path(), a.draft, render_mod.gsap_path()))
        page.evaluate("document.fonts.ready")
        try:
            page.wait_for_function("() => !!window.gsap", timeout=15000)
        except Exception:
            print("RENDER: GSAP لم يتحمّل", flush=True)
        for r in rows:
            s, total = r["s"], r["total"]
            done = 0
            for j, (entry, n, line) in enumerate(zip(r["row"], r["frames"], r["lines"])):
                chunk = chunks / ("%02d_%02d.mp4" % (s, j + 1))
                def draw(i):
                    page.evaluate("draw(%d, %s, %r, %r, %r, %s, %s)" % (
                        s, json.dumps(line), (done + i) / float(total), i / float(a.fps),
                        (done + i) / float(a.fps), json.dumps(r["spec"]),
                        json.dumps(entry.get("words") or [])))
                if chunk.exists() and chunk.stat().st_size > 10000:
                    draw(0)  # إعادة بناء حالة الصفحة زي ما لو كان اتخد قبل كده
                    done += n
                    done_frames += n
                    continue
                if a.budget and (time.time() - started) > float(a.budget):
                    browser.close()
                    print("BUDGET: وقفت عند %s (%d فريم اتخدوا في %.0fs)"
                          % (chunk.name, done_frames, time.time() - started), flush=True)
                    sys.exit(3)
                enc = subprocess.Popen(
                    ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe",
                     "-framerate", str(a.fps), "-i", "-", "-c:v", "libx264", "-crf", "22",
                     "-pix_fmt", "yuv420p", str(chunk)], stdin=subprocess.PIPE)
                try:
                    for i in range(n):
                        draw(i)
                        enc.stdin.write(page.screenshot(type="jpeg", quality=88))
                finally:
                    enc.stdin.close()
                    rc = enc.wait()
                if rc != 0:
                    print("FFMPEG FAILED on %s" % chunk.name, flush=True)
                    sys.exit(1)
                done += n
                done_frames += n
                print("CHUNK %s: %d فريم (%.0fs)" % (chunk.name, n, time.time() - started), flush=True)
        browser.close()
    if all_done():
        out = assemble(rows, chunks, parts, a.out, a.fps)
        print("OUT: %s | %.1f ثانية" % (out, render_mod.duration(out)), flush=True)
    else:
        print("PARTIAL: لسه فيه سطور ناقصة - شغّل تاني", flush=True)


if __name__ == "__main__":
    main()
