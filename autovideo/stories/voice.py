"""صوت الحلقة من مسار الصوت الموجود في المشروع (autovideo/media/audio.py).

المسار ده هو نفسه اللي الفيديوهات العادية بتستخدمه: Azure Speech لو المفتاح
متظبط (خدمة رسمية)، وإلا edge-tts مع إعادة المحاولة وتغيير الصوت وكشف
التعليق الفاضي. مفيش نداء edge-tts مباشر هنا، عشان أي سطر فاشل ياخد فرصته
قبل ما الحلقة تقف.
"""
import os

from autovideo import config
from autovideo.media import audio as media_audio
from autovideo.media.video import duration
from autovideo.stories import scriptdoc


def engine(cfg=None):
    """اسم محرك الصوت اللي هيتشغّل فعلاً، للتسجيل في اللوج والمانيفست."""
    cfg = config.CFG if cfg is None else cfg
    provider = str(cfg.get("tts_provider") or "azure").strip().lower()
    if provider == "azure":
        try:
            from autovideo.media import azure_tts
            if azure_tts.available(cfg):
                return "azure"
            return "edge-tts (azure key/region not configured)"
        except Exception:
            return "edge-tts (azure module unavailable)"
    return provider or "edge-tts"


def speak(doc, work, cfg=None, log=print):
    """كل سطر -> ملف mp3 في work/، وبيرجع [[(path, seconds), ...], ...] لكل قسم."""
    cfg = config.CFG if cfg is None else cfg
    os.makedirs(work, exist_ok=True)
    label = engine(cfg)
    log("VOICE: engine=%s work=%s" % (label, work))
    out = []
    n = 0
    for si, (_head, lines) in enumerate(doc.sections, 1):
        row = []
        for li, line in enumerate(lines, 1):
            path = media_audio.make_audio(n, {"tts": line}, work=work, cfg=cfg)
            sec = float(duration(path) or 0)
            if sec <= 0.05:
                raise scriptdoc.StoryBlocked("سطر %d.%d طلع صوته %.2f ثانية" % (si, li, sec))
            row.append((path, sec))
            log("VOICE %d.%d %.2fs" % (si, li, sec))
            n += 1
        out.append(row)
    total = sum(s for row in out for _p, s in row)
    log("VOICE: %d سطر، إجمالي %.1f ثانية" % (n, total))
    return out, label
