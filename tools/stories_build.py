"""بناء حلقة «حكايات النور» من سكربت موجود: صوت مخزّن + رندر بالقطع.

نفس محرك autovideo.stories (voice/compose/render) من غير أي تعديل عليه.
الفايدة: الصوت بيتخزن باسم هاش النص فإعادة التشغيل ماتعيدوش، ورندر.render
بيتخطى أي جزء خلص، فالأمر يقدر يتكرر ويكمّل من مكانه.

    python3 tools/stories_build.py --script samples/stories/aqra-abras-ama.md \
        --out work/stories/aqra-abras-ama.mp4 --work work/stories/build-aqra \
        --fps 30 --no-draft --title-card --budget 95
"""
import argparse
import hashlib
import os
import pathlib

from autovideo import config
from autovideo.media import audio as media_audio
from autovideo.media.video import duration
from autovideo.stories import compose, guard, render, scriptdoc, words as words_mod
from autovideo.stories.episode import _silent_mp3, assert_guard_clean


class _WithSections(object):
    def __init__(self, sections):
        self.sections = sections


def audio_for(doc, work, cfg, log=print):
    adir = pathlib.Path(work) / "audio"
    adir.mkdir(parents=True, exist_ok=True)
    rows = []
    made = kept = 0
    for si, (_head, lines) in enumerate(doc.sections, 1):
        row = []
        for line in lines:
            key = hashlib.sha1(line.encode("utf-8")).hexdigest()[:16]
            mp3 = adir / ("s_%s.mp3" % key)
            vtt = adir / ("s_%s.vtt" % key)
            if not (mp3.exists() and mp3.stat().st_size > 1000):
                idx = int(key[:8], 16) % 1000000
                tmp = media_audio.make_audio(idx, {"tts": line}, work=str(adir), cfg=cfg)
                os.replace(tmp, mp3)
                tvtt = os.path.splitext(str(tmp))[0] + ".vtt"
                if os.path.exists(tvtt):
                    os.replace(tvtt, vtt)
                made += 1
            else:
                kept += 1
            sec = float(duration(str(mp3)) or 0)
            timed, sync = words_mod.words_for(line, words_mod.parse_vtt(str(vtt)), sec)
            row.append({"mp3": str(mp3), "seconds": sec,
                        "words": [[w, round(a, 3), round(b, 3)] for w, a, b in timed],
                        "sync": sync})
        rows.append(row)
    log("AUDIO: %d سطر جديد، %d من الكاش، إجمالي %.1f ثانية"
        % (made, kept, sum(d["seconds"] for r in rows for d in r)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script", required=True)
    ap.add_argument("--sections", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--work", default="")
    ap.add_argument("--fps", type=int, default=render.FPS)
    ap.add_argument("--gap", type=float, default=render.GAP)
    ap.add_argument("--title-card", action="store_true")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--budget", type=float, default=None)
    ap.add_argument("--audio-only", action="store_true")
    a = ap.parse_args()

    doc = scriptdoc.parse(pathlib.Path(a.script).read_text(encoding="utf-8"))
    if a.sections:
        lo, _, hi = a.sections.partition("-")
        lo, hi = int(lo), int(hi or lo)
        doc = scriptdoc.Doc(doc.title, doc.meta, doc.sections[lo - 1:hi])
    print("SCRIPT: %s | %s | %d أقسام | %d سطر"
          % (a.script, doc.title, len(doc.sections), doc.count_lines()), flush=True)
    assert_guard_clean(doc, list(guard.audit(doc.lines, cfg=config.CFG, log=print)), log=print)

    work = pathlib.Path(a.work or "work/stories/build")
    out = a.out or "work/stories/episode.mp4"
    audio = audio_for(doc, work, config.CFG, log=print)
    if a.audio_only:
        return
    specs = compose.specs_for(doc)
    print("BEATS: " + ", ".join(compose.beats_for(doc)), flush=True)
    doc_for_render = doc
    if a.title_card and doc.title:
        secs = 2.6
        mp3 = _silent_mp3(work / "title.mp3", secs)
        first_bg = (specs[0] or {}).get("bg", "dawn") if specs else "dawn"
        audio = [[{"mp3": mp3, "seconds": secs, "words": [], "sync": "silent"}]] + audio
        specs = [{"title": doc.title, "bg": first_bg, "cast": []}] + specs
        doc_for_render = _WithSections([("0. العنوان", [doc.title])] + doc.sections)
    render.render(doc_for_render, audio, out, work, fps=a.fps, gap=a.gap,
                  budget=a.budget, log=print, specs=specs, draft=a.draft)
    print("OUT: %s | %.1f ثانية" % (out, render.duration(out)), flush=True)


if __name__ == "__main__":
    main()
