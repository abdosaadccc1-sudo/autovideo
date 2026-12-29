"""صوت الحلقة من مسار الصوت الموجود في المشروع (autovideo/media/audio.py).

المسار ده هو نفسه اللي الفيديوهات العادية بتستخدمه: Azure Speech لو المفتاح
متظبط (خدمة رسمية)، وإلا edge-tts مع إعادة المحاولة وتغيير الصوت وكشف
التعليق الفاضي. مفيش نداء edge-tts مباشر هنا، عشان أي سطر فاشل ياخد فرصته
قبل ما الحلقة تقف.
"""
import hashlib
import os
import shutil

from autovideo import config
from autovideo.media import audio as media_audio
from autovideo.media.video import duration
from autovideo.stories import scriptdoc, words as words_mod


# صوت المشروع: حمدان (ar-AE-HamdanNeural) بسرعة -8% — اختيار عبود ٢٦ ديسمبر
# مايقعش على الافتراضي ar-AE-HamdanNeural لما config.json مفيهوش voice.
PROJECT_VOICE = "ar-AE-HamdanNeural"
PROJECT_RATE = "-8%"


def project_cfg(cfg=None):
    """إعداد الصوت اللي الحلقة هتترندر بيه، وبيتسجّل في المانيifest."""
    import copy
    base = cfg if cfg is not None else config.CFG
    out = copy.deepcopy(dict(base or {}))
    out["voice"] = out.get("voice") or PROJECT_VOICE
    out["voice_rate"] = out.get("voice_rate") or PROJECT_RATE
    return out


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
    cfg = project_cfg(cfg)
    os.makedirs(work, exist_ok=True)
    label = engine(cfg)
    log("VOICE: engine=%s voice=%s rate=%s work=%s"
        % (label, cfg.get("voice"), cfg.get("voice_rate"), work))
    out = []
    n = 0
    syncs = {}
    for si, (_head, lines) in enumerate(doc.sections, 1):
        row = []
        for li, line in enumerate(lines, 1):
            # كاش بسيط: نفس النص + نفس الصوت + نفس السرعة -> مش بنعيد التوليد
            _key = hashlib.sha1(("%s|%s|%s" % (
                line, cfg.get("voice"), cfg.get("voice_rate"))).encode("utf-8")).hexdigest()[:10]
            _cached = work / ("c-%d-%s.mp3" % (n, _key))
            _cvtt = work / ("c-%d-%s.vtt" % (n, _key))
            if _cached.exists() and _cached.stat().st_size > 2000 and _cvtt.exists():
                path = str(_cached)
                log("VOICE %d.%d (كاش)" % (si, li))
            else:
                path = media_audio.make_audio(n, {"tts": line}, work=work, cfg=cfg,
                                              kind="story")
                try:
                    shutil.copyfile(path, str(_cached))
                    _v = os.path.splitext(str(path))[0] + ".vtt"
                    if os.path.exists(_v):
                        shutil.copyfile(_v, str(_cvtt))
                except OSError:
                    pass
            sec = float(duration(path) or 0)
            if sec <= 0.05:
                raise scriptdoc.StoryBlocked("سطر %d.%d طلع صوته %.2f ثانية" % (si, li, sec))
            vtt = os.path.splitext(str(path))[0] + ".vtt"
            timed, sync = words_mod.words_for(line, words_mod.parse_vtt(vtt), sec)
            row.append({"mp3": path, "seconds": sec,
                        "words": [[w, round(a, 3), round(b, 3)] for w, a, b in timed],
                        "sync": sync})
            syncs[sync] = syncs.get(sync, 0) + 1
            log("VOICE %d.%d %.2fs sync=%s" % (si, li, sec, sync))
            n += 1
        out.append(row)
    total = sum(d["seconds"] for row in out for d in row)
    log("VOICE: %d سطر، إجمالي %.1f ثانية، التزامن: %s" % (n, total, syncs or "لا شيء"))
    return out, label, syncs
