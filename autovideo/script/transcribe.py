"""faster-whisper: تفريغ صوت/فيديو لنص على CPU، من غير ما يعطّل أي حاجة لو مش متثبت.

موديول مستقل: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا النشر.

- المحرك: faster-whisper (MIT) فوق CTranslate2 — بيشتغل على CPU بـ`int8`،
  مش محتاج كارت رسومات. الموديل بيتنزّل أول مرة وبيتخزن في الكاش.
- **الاستيراد مؤجل:** الحزمة مش في `requirements.txt` (تقيلة، ومش كل تشغيل
  محتاجها). لو مش متثبتة، `available()` بترجع False و`transcribe()` بترجع None
  مع سطر لوج — مفيش ImportError بيطلع.
- **فشل مقفول:** أي خطأ (ملف مش موجود، موديل، تفريغ) = None + سطر لوج.
- مفيش أي شبكة هنا غير تنزيل الموديل اللي بيعمله المحرك نفسه.

الاستخدام من الطرفية:
    python -m autovideo.script.transcribe --file clip.mp4
    python -m autovideo.script.transcribe --file clip.mp4 --srt clip.srt
"""
import json
import os
import sys

SOURCE = "faster-whisper"
DEFAULT_MODEL = "small"
DEFAULT_DEVICE = "cpu"
DEFAULT_COMPUTE = "int8"


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def cache_dir():
    """مجلد الموديلات: متغير البيئة، وإلا ~/.cache/autovideo/whisper."""
    env = (os.environ.get("AV_WHISPER_DIR") or "").strip()
    if env:
        return os.path.abspath(env)
    return os.path.join(os.path.expanduser("~"), ".cache", "autovideo", "whisper")


def available():
    """هل الحزمة متثبتة؟ من غير ما نرمي استثناء."""
    try:
        import faster_whisper  # noqa: F401
    except Exception:
        return False
    return True


def _model_factory():
    """باني الموديل الحقيقي — بيتنادى مرة واحدة، وبيتبدّل في الاختبارات."""
    from faster_whisper import WhisperModel
    return WhisperModel


def format_timestamp(seconds):
    """HH:MM:SS,mmm — الشكل اللي SRT بيطلبه."""
    try:
        total = float(seconds)
    except (TypeError, ValueError):
        total = 0.0
    if total < 0:
        total = 0.0
    millis = int(total * 1000 + 0.5)  # تقريب لأعلى عند النص، مش تقريب البنك
    hours, rest = divmod(millis, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    secs, ms = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, ms)


def clean_segments(raw):
    """شرائح بالشكل الثابت: start/end أرقام، ونص من غير فراغات زيادة.

    الشريحة الفاضية بتتشال، والترتيب بيتظبط بالبداية.
    """
    segments = []
    for item in raw or []:
        if isinstance(item, dict):
            start = item.get("start")
            end = item.get("end")
            text = item.get("text")
        else:
            start = getattr(item, "start", None)
            end = getattr(item, "end", None)
            text = getattr(item, "text", None)
        try:
            start = float(start)
        except (TypeError, ValueError):
            continue
        try:
            end = float(end)
        except (TypeError, ValueError):
            end = start
        if end < start:
            end = start
        body = " ".join(str(text or "").split())
        if not body:
            continue
        segments.append({"start": start, "end": end, "text": body})
    segments.sort(key=lambda seg: (seg["start"], seg["end"]))
    return segments


def to_text(segments):
    """النص كله في سطر واحد، من غير تكرار."""
    return " ".join(seg["text"] for seg in segments).strip()


def to_srt(segments):
    """ملف SRT من الشرائح، بترقيم من ١."""
    blocks = []
    for index, seg in enumerate(segments, start=1):
        blocks.append("%d\n%s --> %s\n%s" % (
            index, format_timestamp(seg["start"]), format_timestamp(seg["end"]),
            seg["text"]))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def transcribe(path, model_size=DEFAULT_MODEL, language=None,
               device=DEFAULT_DEVICE, compute_type=DEFAULT_COMPUTE,
               model_factory=None, log=print, download_root=None):
    """تفريغ ملف صوت/فيديو، أو None لو حصل أي فشل.

    بترجّع dict: `segments` و`text` و`language` و`language_probability`
    و`duration` و`model`.
    """
    target = str(path or "").strip()
    if not target:
        _say(log, "WHISPER: مفيش ملف")
        return None
    if not os.path.exists(target):
        _say(log, "WHISPER: الملف مش موجود - %s" % target)
        return None
    factory = model_factory
    if factory is None:
        if not available():
            _say(log, "WHISPER: الحزمة مش متثبتة (pip install faster-whisper)")
            return None
        try:
            factory = _model_factory()
        except Exception as e:
            _say(log, "WHISPER: تحميل المحرك فشل - %r" % (e,))
            return None
    try:
        model = factory(str(model_size or DEFAULT_MODEL),
                        device=str(device or DEFAULT_DEVICE),
                        compute_type=str(compute_type or DEFAULT_COMPUTE),
                        download_root=str(download_root or cache_dir()))
    except Exception as e:
        _say(log, "WHISPER: الموديل ماقدرتش أحمّله - %r" % (e,))
        return None
    try:
        segments_iter, info = model.transcribe(target, language=language or None,
                                               vad_filter=True)
        raw = list(segments_iter)
    except Exception as e:
        _say(log, "WHISPER: التفريغ فشل - %r" % (e,))
        return None
    segments = clean_segments(raw)
    if not segments:
        _say(log, "WHISPER: مفيش كلام في الملف - %s" % target)
        return None
    return {
        "segments": segments,
        "text": to_text(segments),
        "language": str(getattr(info, "language", "") or ""),
        "language_probability": float(getattr(info, "language_probability", 0.0) or 0.0),
        "duration": float(getattr(info, "duration", 0.0) or 0.0),
        "model": str(model_size or DEFAULT_MODEL),
    }


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="تفريغ صوت/فيديو بـfaster-whisper")
    parser.add_argument("--file", required=True)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--language", default=None)
    parser.add_argument("--srt", default=None)
    args = parser.parse_args(argv)
    result = transcribe(args.file, model_size=args.model, language=args.language)
    if not result:
        print("مفيش تفريغ")
        return 1
    if args.srt:
        with open(args.srt, "w", encoding="utf-8") as f:
            f.write(to_srt(result["segments"]))
        print("اتكتب: %s" % args.srt)
    print(json.dumps({"language": result["language"],
                      "segments": len(result["segments"]),
                      "chars": len(result["text"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
