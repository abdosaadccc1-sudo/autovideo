"""توقيت الكلمات لكل سطر من ملف الـVTT اللي بيتولد مع الصوت نفسه.

edge-tts وAzure الاتنين بيرجّعوا ترجمة بوقت لكل مقطع، فبنستخدمها بدل ما نفترض
فاصل ثابت. لو مفيش VTT، بنوزّع على مدة الصوت ونعلّم إن التزامن تقديري.
"""
import re

_TS = re.compile(r"(\d+):(\d+):(\d+)[.,](\d+)\s*-->\s*(\d+):(\d+):(\d+)[.,](\d+)")


def _sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_vtt(path):
    """[(start, end, text)] من ملف VTT، أو [] لو الملف مش موجود/فاضي."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except (OSError, TypeError):
        return []
    cues = []
    for block in text.replace("\r", "").split("\n\n"):
        lines = [l for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        span, body = None, []
        for line in lines:
            m = _TS.search(line)
            if m and span is None:
                g = m.groups()
                span = (_sec(*g[:4]), _sec(*g[4:]))
            elif span is not None and "-->" not in line:
                body.append(line.strip())
        if span and body:
            cues.append((span[0], span[1], " ".join(body)))
    cues.sort(key=lambda c: c[0])
    return cues


def words_for(line, cues, seconds):
    """[(word, start, end)] + نوع التزامن: vtt-words / vtt-span / estimated."""
    words = str(line or "").split()
    if not words:
        return [], "empty"
    # 1) الـVTT فيه كلمة لكل مقطع: أدق حاجة
    if cues and len(cues) == len(words):
        return [(words[i], cues[i][0], cues[i][1]) for i in range(len(words))], "vtt-words"
    # 2) الـVTT فيه مقاطع بجمل قصيرة: بنوزّع مدة كل مقطع على كلماته بالحرف
    flat = []
    for st, en, txt in cues or []:
        parts = txt.split()
        if not parts:
            continue
        total = sum(len(p) for p in parts) or 1
        t = st
        for p in parts:
            d = max(0.0, en - st) * len(p) / total
            flat.append((p, t, t + d))
            t += d
    if len(flat) == len(words):
        return [(words[i], flat[i][1], flat[i][2]) for i in range(len(words))], "vtt-words"
    # 3) نطاق الكلام الحقيقي من الـVTT، والتوزيع بالحرف جواه
    try:
        sec = float(seconds)
    except (TypeError, ValueError):
        sec = 0.0
    if cues:
        start, end = cues[0][0], max(c[1] for c in cues)
        mode = "vtt-span"
    else:
        start, end = 0.0, sec
        mode = "estimated"
    end = max(end, start + 0.2)
    total = sum(len(w) for w in words) or 1
    out, t = [], start
    for w in words:
        d = (end - start) * len(w) / total
        out.append((w, t, t + d))
        t += d
    return out, mode
