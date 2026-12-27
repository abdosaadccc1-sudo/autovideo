"""مقطع تجريبي قصير من حلقة «حكايات النور» — للمراجعة بس، مفيش نشر.

    python3 tools/stories_demo.py --script samples/stories/nesit-man-kont.md \
        --sections 1-3 --fps 30 --title-card --out work/stories/demo.mp4

الملف ده إضافة: بيستخدم نفس موديولات autovideo.stories (voice/compose/render)
من غير أي تعديل عليها، وبيقص أول كام قسم من سكربت موجود عشان المقطع يبقى
١٥–٣٠ ثانية.
"""
import argparse
import pathlib
import subprocess

from autovideo import config
from autovideo.stories import compose, guard, render, scriptdoc, voice
from autovideo.stories.episode import _silent_mp3, assert_guard_clean


class _WithSections(object):
    def __init__(self, sections):
        self.sections = sections


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", default="samples/stories/nesit-man-kont.md")
    ap.add_argument("--sections", default="1-3")
    ap.add_argument("--out", default="work/stories/demo.mp4")
    ap.add_argument("--work", default="work/stories/build-demo")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--title-card", action="store_true")
    ap.add_argument("--draft", action="store_true")
    a = ap.parse_args()

    doc = scriptdoc.parse(pathlib.Path(a.script).read_text(encoding="utf-8"))
    lo, _, hi = a.sections.partition("-")
    lo, hi = int(lo), int(hi or lo)
    doc = scriptdoc.Doc(doc.title, doc.meta, doc.sections[lo - 1:hi])
    print("SCRIPT: %s | %s | أقسام %d-%d | %d سطر"
          % (a.script, doc.title, lo, hi, doc.count_lines()), flush=True)

    issues = list(guard.audit(doc.lines, cfg=config.CFG, log=print))
    assert_guard_clean(doc, issues, log=print)

    work = pathlib.Path(a.work)
    audio, engine, syncs = voice.speak(doc, work / "audio", cfg=config.CFG, log=print)
    specs = compose.specs_for(doc)
    print("BEATS: " + ", ".join(compose.beat(h, l) for h, l in doc.sections), flush=True)

    doc_for_render = doc
    if a.title_card and doc.title:
        secs = 2.6
        mp3 = _silent_mp3(work / "title.mp3", secs)
        first_bg = (specs[0] or {}).get("bg", "dawn") if specs else "dawn"
        audio = [[{"mp3": mp3, "seconds": secs, "words": [], "sync": "silent"}]] + audio
        specs = [{"title": doc.title, "bg": first_bg, "cast": []}] + specs
        doc_for_render = _WithSections([("0. العنوان", [doc.title])] + doc.sections)

    out = render.render(doc_for_render, audio, a.out, work, fps=a.fps,
                        budget=None, log=print, specs=specs, draft=a.draft)
    print("OUT: %s | %.1f ثانية | %.1f ميجا"
          % (out, render.duration(out), pathlib.Path(out).stat().st_size / 1048576.0), flush=True)


if __name__ == "__main__":
    main()
