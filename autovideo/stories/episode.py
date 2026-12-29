"""بناء حلقة «حكايات النور» كاملة: سكربت -> حارس شرعي -> صوت -> رندر -> mp4.

مفيش أي نشر هنا: المخرج ملف mp4 + script.md + episode.json للمراجعة.

    python -m autovideo.stories.episode --mode sample
    python -m autovideo.stories.episode --mode gemini --topic "قصة أصحاب الكهف"
"""
import argparse
import json
import os
import pathlib
import subprocess
import time

from autovideo import config
from autovideo.stories import compose, render, scriptdoc, voice

DEFAULT_SCRIPT = os.path.join("samples", "ep01", "script.md")


class _WithSections(object):
    """غلاف بسيط: الرندر بيقرا .sections بس، وبنضيف عليه كارت العنوان."""

    def __init__(self, sections):
        self.sections = sections


def _silent_mp3(path, seconds):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "anullsrc=r=48000:cl=mono", "-t", "%.2f" % seconds,
                    "-q:a", "9", str(path)], check=True)
    return str(path)


def assert_guard_clean(doc, issues, log=print):
    """أي مخالفة شرعية = الحلقة تقف هنا (exit 2)، مش تكمل لرندر."""
    if not issues:
        log("GUARD: سليم (%d سطر)" % doc.count_lines())
        return
    log("GUARD: رفض الحلقة - %d مخالفة" % len(issues))
    for it in issues[:10]:
        log("  - [%s] %s | %s" % (it.get("kind") or "?", it.get("why") or "?",
                                  str(it.get("sentence") or "")[:90]))
    raise SystemExit(2)


def _load_script(mode, topic, script_path, log):
    if mode == "sample":
        path = script_path or os.path.join(config.BASE, DEFAULT_SCRIPT)
        doc = scriptdoc.parse(pathlib.Path(path).read_text(encoding="utf-8"))
        log("SCRIPT: عينة من %s" % path)
        return doc, pathlib.Path(path).read_text(encoding="utf-8")
    if mode == "gemini":
        from autovideo.stories import script_gen
        doc = script_gen.generate(topic, cfg=config.CFG, log=log)
        return doc, doc.to_markdown()
    raise SystemExit("mode مش معروف: %s" % mode)


def upload_drive(path, cfg=None, log=print):
    """رفع الحلقة على Google Drive بمسار المشروع (نفس اللي الفيديوهات العادية بتستخدمه)."""
    try:
        from autovideo.publish import drive
    except Exception as e:
        log("DRIVE: موديول الرفع مش موجود: %s" % e)
        return None
    try:
        res = drive.upload_final(path, cfg=cfg, log=log)
    except Exception as e:
        log("DRIVE: الرفع فشل: %s" % e)
        return None
    log("DRIVE: %s" % (res,))
    return res


def _gemini_json(prompt):
    """نفس مسار جيميني اللي السكربت بيستخدمه، بس بيرجع JSON متفسّر."""
    from autovideo.script import writer
    from autovideo.stories import script_gen
    return script_gen._json_from(writer.gemini(prompt, cfg=config.CFG, role="script"))


def _tashkeel_doc(doc, mode, log=print):
    """تشكيل سطور الحلقة قبل الصوت.

    المحرك بيخمّن الحركات لما النص يبقى من غير تشكيل، وده مصدر معظم أخطاء
    النطق. أي سطر اتغيّرت كلماته (تشابه أقل من الحد) بيرجع لصورته الأصلية
    جوه add_tashkeel نفسه، فالحارس اللي عدّى قبل كده بيفضل سليم.
    """
    from autovideo.media import text as media_text
    flat = list(doc.lines)
    data = {"scenes": [{"narration": line} for line in flat]}
    media_text.add_tashkeel(data, _gemini_json, mode=mode, cfg=config.CFG)
    spoken = [sc.get("tts") or sc.get("narration") for sc in data["scenes"]]
    changed = sum(1 for a, b in zip(flat, spoken) if a != b)
    log("TASHKEEL: %d/%d سطر (%s)" % (changed, len(flat), mode))
    k = 0
    sections = []
    for head, lines in doc.sections:
        new = []
        for line in lines:
            new.append(spoken[k] if k < len(spoken) else line)
            k += 1
        sections.append((head, new))
    return scriptdoc.Doc(doc.title, doc.meta, sections)


def build(mode="sample", topic="", script_path="", out="", work="", fps=render.FPS,
          gap=render.GAP, budget=None, drive_upload=False, script_only=False, draft=True,
          title_card=False, tashkeel="", publish=False, privacy="public", log=print):
    out = pathlib.Path(out or os.path.join(config.BASE, "work", "stories", "episode.mp4"))
    work = pathlib.Path(work or (out.parent / "build"))
    work.mkdir(parents=True, exist_ok=True)
    started = time.time()
    t0 = time.time()
    doc, md = _load_script(mode, topic, script_path, log)
    (out.parent).mkdir(parents=True, exist_ok=True)
    # اسم الملف مربوط بالسكربت: تشغيل أكتر من سكربت في نفس المجلد مايمسحش سجل التاني
    (out.parent / (out.stem + ".md")).write_text(md, encoding="utf-8")
    log("SCRIPT: %.1fs" % (time.time() - t0))

    t0 = time.time()
    from autovideo.stories import guard
    issues = list(guard.audit(doc.lines, cfg=config.CFG, log=log))
    if mode == "gemini":
        from autovideo.stories import script_gen
        issues += list(script_gen.issues(doc, config.CFG))
    assert_guard_clean(doc, issues, log=log)
    log("GUARD: %.1fs" % (time.time() - t0))

    if tashkeel and tashkeel != "none":
        t0 = time.time()
        doc = _tashkeel_doc(doc, tashkeel, log=log)
        log("TASHKEEL: %.1fs" % (time.time() - t0))

    if script_only:
        log("STORIES SCRIPT-ONLY: الحلقة اتكتبت وعدّت الحارس، مفيش صوت ولا رندر")
        return {"mode": mode, "sections": len(doc.sections), "lines": doc.count_lines()}

    t0 = time.time()
    audio, engine, syncs = voice.speak(doc, work / "audio", cfg=config.CFG, log=log)
    log("VOICE: %.1fs (%s، التزامن %s)" % (time.time() - t0, engine, syncs))

    t0 = time.time()
    # قاعدة عبود: مفيش تكرار لموضوع اتعمل قبل كده
    from autovideo.stories import topic_guard
    topic_guard.assert_new(doc.title, log=log)
    specs = compose.specs_for_each_line(doc, compose.beats_for(doc))
    # قاعدة عبود (٢٨ ديسمبر): مشهد مفيهوش الشخصية اللي النص بيذكرها = مرفوض
    _flat = [s[0] if isinstance(s, (list, tuple)) else s for s in specs]
    compose.assert_scenes_match(doc, _flat)
    log("SCENES: " + ", ".join(compose.beat(h, l) for h, l in doc.sections))
    doc_for_render = doc
    if title_card and doc.title:
        secs = 2.6
        mp3 = _silent_mp3(work / "title.mp3", secs)
        first_bg = ((specs[0][0] if isinstance(specs[0], (list, tuple)) else specs[0]) or {}).get("bg", "dawn") if specs else "dawn"
        audio = [[{"mp3": mp3, "seconds": secs, "words": [], "sync": "silent"}]] + audio
        specs = [{"title": doc.title, "bg": first_bg, "cast": []}] + specs
        doc_for_render = _WithSections([("0. العنوان", [doc.title])] + doc.sections)
        log("TITLE: كارت عنوان %.1f ثانية" % secs)
    render.render(doc_for_render, audio, out, work, fps=fps, gap=gap, budget=budget, log=log,
                  specs=specs, draft=draft)
    log("RENDER: %.1fs" % (time.time() - t0))

    cover = None
    cover_source = ""
    cover_note = ""
    t0 = time.time()
    # الغلاف: صورة سينمائية من الموديل الأول، والرسم المسطح خطة بديلة مقفولة.
    # الغلاف مايمنعش النشر: أي فشل هنا بيكمّل الحلقة عادي.
    try:
        from autovideo.stories import cover_ai
        cover = cover_ai.render_cover_ai(doc_for_render, out.with_name("cover.jpg"), log=log)
        if cover:
            cover_source = "ai"
            log("COVER-AI: %.1fs" % (time.time() - t0))
    except Exception as e:
        cover_note = str(e)[:200]
        log("COVER-AI: فشل (%r) - بنرجع للرسم المسطح" % (e,))
        cover = None
    if not cover:
        try:
            t0 = time.time()
            cover = render.render_cover(doc_for_render, _flat, out.with_name("cover.jpg"), work,
                                            section=None, log=log)
            cover_source = "flat"
            log("COVER: %.1fs" % (time.time() - t0))
        except Exception as e:
            log("COVER: فشل (%r) - الحلقة كمّلت" % (e,))

    link = upload_drive(out, config.CFG, log=log) if drive_upload else None

    yt_id = ""
    if publish:
        from autovideo.stories import publish as publish_mod
        yt_id = publish_mod.publish_episode(out, doc.title, topic=topic,
                                           privacy=privacy, cfg=config.CFG,
                                           log=log) or ""

    manifest = {
        # العنوان العربي هو مصدر العنوان في النشر. من غيره publish_all بيرجع
        # لاسم الملف، وده اللي نشر "ashab-al-ukhdud-v2" على يوتيوب وفيسبوك.
        "title": str(doc.title or "").strip(),
        "mode": mode, "topic": topic, "engine": engine,
        "sections": len(doc.sections), "lines": doc.count_lines(),
        "beats": compose.beats_for(doc),
        "fps": fps, "gap": gap, "draft": bool(draft), "title_card": bool(title_card),
        "voice_seconds": round(sum(d["seconds"] for row in audio for d in row), 2),
        "word_sync": syncs,
        "video_seconds": round(render.duration(out), 2),
        "size_bytes": out.stat().st_size,
        "size_mb": round(out.stat().st_size / 1048576.0, 2),
        "total_seconds": round(time.time() - started, 1),
        "out": str(out),
        "voice_id": str(voice.project_cfg(config.CFG).get("voice") or ""),
        "cover": str(cover) if cover else "",
        "cover_source": cover_source,
        "cover_note": cover_note,
        "drive": str(link) if link else "",
        "youtube": yt_id,
        "youtube_url": ("https://youtu.be/" + yt_id) if yt_id else "",
        "tashkeel": tashkeel or "",
        "privacy": privacy if publish else "",
    }
    (out.parent / (out.stem + ".json")).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    log("STORIES DONE: %(video_seconds).1fs فيديو، %(size_mb).2f ميجا، %(lines)d سطر، "
        "صوت %(engine)s، %(total_seconds).0fs إجمالي" % manifest)
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="sample", choices=["sample", "gemini"])
    ap.add_argument("--topic", default="")
    ap.add_argument("--script", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--work", default="")
    ap.add_argument("--fps", type=int, default=render.FPS)
    ap.add_argument("--gap", type=float, default=render.GAP)
    ap.add_argument("--budget", type=float, default=None)
    ap.add_argument("--drive", action="store_true")
    ap.add_argument("--script-only", action="store_true")
    ap.add_argument("--no-draft", action="store_true")
    ap.add_argument("--title-card", action="store_true")
    ap.add_argument("--tashkeel", default="",
                    choices=["", "none", "minimal", "light", "full"])
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--privacy", default="public",
                    choices=["public", "unlisted", "private"])
    a = ap.parse_args(argv)
    build(mode=a.mode, topic=a.topic, script_path=a.script, out=a.out, work=a.work,
          fps=a.fps, gap=a.gap, budget=a.budget, drive_upload=a.drive,
          script_only=a.script_only, draft=not a.no_draft, title_card=a.title_card,
          tashkeel=a.tashkeel, publish=a.publish, privacy=a.privacy)


if __name__ == "__main__":
    main()
