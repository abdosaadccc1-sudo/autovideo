"""بناء الخط الزمني: من vtt المشاهد + أوقات البداية اللي الدمج حسبها.

edge-tts بيكتب لكل مشهد ملف <i>.vtt بأسطر قصيرة (كلمتين-ست كلمات) ووقتها
نسبة لصوت المشهد. الفيديو النهائي بيدمج المشاهد بانتقالات 0.5 ثانية، وبيعرف
بداية كل مشهد في job["scene_starts"]، فالوقت المطلق لأي سطر = بداية المشهد +
وقته في الـvtt.

لو الترجمة مقفولة (subs=false) مافيش vtt، فبنقسّم نص المشهد لجمل بنفس
الترقيم وبنوزّع الوقت على الجمل بنسبة عدد حروفها - تقريب مقبول بيخلّي
المقاطع تشتغل حتى من غير ترجمة.
"""
import os
import re

from autovideo.clips.select import Cue, Sentence, is_sentence_end

FADE_SECONDS = 0.5          # نفس قيمة انتقالات الدمج
_TIMESTAMP = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?")
_TAGS = re.compile(r"<[^>]+>")


def _ts(text):
    """'00:00:12.345' أو '00:12.3' أو '12.3' → ثواني. None لو مش وقت."""
    m = _TIMESTAMP.match((text or "").strip())
    if not m:
        return None
    h, mi, s, frac = m.groups()
    total = int(mi) * 60 + int(s)
    if h:
        total += int(h) * 3600
    if frac:
        total += int(frac.ljust(3, "0")[:3]) / 1000.0
    return float(total)


def parse_vtt(raw):
    """[(start, end, text)] من محتوى vtt. بيتجاهل الهيدر وأي بلوك مش وقته."""
    out = []
    if not raw:
        return out
    for block in re.split(r"\n\s*\n", raw.replace("\r\n", "\n").replace("\r", "\n")):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        idx = None
        for k, line in enumerate(lines):
            if "-->" in line:
                idx = k
                break
        if idx is None:
            continue          # WEBVTT أو NOTE أو رقم سطر
        left, _, right = lines[idx].partition("-->")
        right = right.strip().split(" ")[0] if right.strip() else ""
        start, end = _ts(left), _ts(right)
        if start is None or end is None or end < start:
            continue
        text = _TAGS.sub("", " ".join(lines[idx + 1:])).strip()
        if text:
            out.append((start, end, text))
    return out


def sentences_from_cues(cues):
    """يجمع الأسطر في جمل كاملة، وبيعلّم أول/آخر جملة في كل مشهد."""
    cues = [c for c in (cues or []) if c.text and c.end > c.start]
    cues.sort(key=lambda c: (c.start, c.scene))
    raw = []
    current = []
    for cue in cues:
        if current and cue.scene != current[-1].scene:
            raw.append(current)
            current = []
        current.append(cue)
        if is_sentence_end(cue.text):
            raw.append(current)
            current = []
    if current:
        raw.append(current)

    sentences = []
    for group in raw:
        sentences.append(Sentence(
            start=group[0].start,
            end=group[-1].end,
            text=" ".join(c.text for c in group).strip(),
            scene=group[0].scene,
            cues=tuple(group),
        ))
    out = []
    for i, s in enumerate(sentences):
        starts = (i == 0) or (sentences[i - 1].scene != s.scene)
        ends = (i == len(sentences) - 1) or (sentences[i + 1].scene != s.scene)
        out.append(Sentence(start=s.start, end=s.end, text=s.text, scene=s.scene,
                            starts_scene=starts, ends_scene=ends, cues=s.cues))
    return out


def split_text(text):
    """يقسّم نص مشهد لجمل عند الترقيم (للحالة اللي مافيهاش vtt)."""
    parts = re.split(r"(?<=[.!?؟…۔])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def sentences_from_scenes(scenes, scene_starts, durations):
    """خط زمني تقريبي من نص المشاهد، لما مافيش ترجمة.

    الوقت بيتوزّع على الجمل بنسبة عدد حروفها: نص المشهد أطول من صوته
    بفروق صغيرة، والتوزيع النسبي أدق من قسمة متساوية.
    """
    out = []
    for i, scene in enumerate(scenes or []):
        if i >= len(scene_starts):
            break
        base = float(scene_starts[i])
        dur = float(durations[i]) if i < len(durations) else 0.0
        if dur <= 0:
            continue
        end = base + max(0.0, dur - FADE_SECONDS)
        text = str((scene or {}).get("tts") or (scene or {}).get("narration") or "")
        parts = split_text(text)
        if not parts:
            continue
        weights = [max(1, len(p)) for p in parts]
        total_w = float(sum(weights))
        at = base
        for k, part in enumerate(parts):
            span = max(0.0, end - base) * weights[k] / total_w
            out.append(Sentence(start=at, end=min(end, at + span), text=part,
                                scene=i))
            at += span
    # إعادة حساب أول/آخر جملة في المشهد بعد التقسيم
    out2 = []
    for k, s in enumerate(out):
        starts = (k == 0) or (out[k - 1].scene != s.scene)
        ends = (k == len(out) - 1) or (out[k + 1].scene != s.scene)
        out2.append(Sentence(start=s.start, end=s.end, text=s.text, scene=s.scene,
                             starts_scene=starts, ends_scene=ends))
    return out2


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().lstrip("\ufeff")
    except OSError:
        return ""


# شكل أول بلوك مش مفهوم: بيتطبع مرة واحدة عشان اللي بعده يعرف الملف شكله
# إيه بدل ما يخمّن (الـvtt اللي مش بيتقرأ = مقاطع فاضية في كل تشغيل).
_UNPARSED_LOGGED = set()


def _note_unparsed(path, raw, log=print):
    if not raw or path in _UNPARSED_LOGGED:
        return
    _UNPARSED_LOGGED.add(path)
    head = " | ".join(x.strip() for x in raw.splitlines()[:3] if x.strip())[:160]
    log("CLIPS: vtt not understood (%s) - first lines: %s" % (path, head))


def timeline_from_job(job, work, duration_fn=None, stats=None, log=print):
    """الجمل بأوقاتها المطلقة في الفيديو النهائي.

    duration_fn(path) بترجع مدة الملف (افتراضيًا media.video.duration_or_zero).
    لو مافيش vtt لأي مشهد، بيرجع لخط زمني تقريبي من نص المشاهد.
    """
    if duration_fn is None:
        from autovideo.media.video import duration_or_zero as duration_fn
    job = job or {}
    scenes = job.get("scenes") or []
    starts = job.get("scene_starts") or []
    if stats is not None:
        stats.update({"scenes": len(scenes), "starts": len(starts),
                      "vtt_files": 0, "cues": 0, "source": ""})
    if not scenes or len(starts) < len(scenes):
        return []
    durations = []
    cues = []
    for i in range(len(scenes)):
        d = duration_fn(os.path.join(work, "%d.mp4" % i))
        durations.append(d)
        base = float(starts[i])
        end = base + max(0.0, d - (FADE_SECONDS if i < len(scenes) - 1 else 0.0))
        raw = _read(os.path.join(work, "%d.vtt" % i))
        parsed = parse_vtt(raw)
        if i == 0:
            # سطر واحد بيقول شكل أول مشهد: عدد الأسطر المقروءة، مداها، ومدة
            # المقطع نفسه - عشان اللي مش مفهوم يبان بالرقم مش بالتخمين.
            log("CLIPS: scene 0 vtt %d cue(s) %s, mp4 %.2fs, start %.2fs"
                % (len(parsed),
                   ("%.2f-%.2fs" % (parsed[0][0], parsed[-1][1])) if parsed else "none",
                   d, base))
        if raw and not parsed:
            _note_unparsed(os.path.join(work, "%d.vtt" % i), raw)
        if raw:
            if stats is not None:
                stats["vtt_files"] = stats.get("vtt_files", 0) + 1
        for s, e, text in parsed:
            a, b = base + s, base + e
            if a >= end:
                continue          # سطر بيبدأ بعد نهاية المشهد: مش بتاعه
            b = min(b, end)       # اللي بيدخل في الانتقال بيتقص بدل ما يتشال
            if b <= a:
                continue
            cues.append(Cue(start=a, end=b, text=text, scene=i))
    if stats is not None:
        stats["cues"] = len(cues)
    if cues:
        got = sentences_from_cues(cues)
        # خط زمني من الترجمة بسطرين لـ21 مشهد مش خط زمني: يبقى الـvtt ناقص أو
        # مش مقروء، ونص المشاهد أدق منه. بنقولها في اللوج بدل ما نسيب
        # المختار فاضي من غير سبب.
        if len(got) >= max(1, len(scenes) // 2):
            if stats is not None:
                stats["source"] = "vtt"
            return got
        if stats is not None:
            stats["source"] = "scenes (vtt too sparse: %d sentence(s))" % len(got)
        return sentences_from_scenes(scenes, starts, durations)
    if stats is not None:
        stats["source"] = "scenes (no vtt)"
    return sentences_from_scenes(scenes, starts, durations)
