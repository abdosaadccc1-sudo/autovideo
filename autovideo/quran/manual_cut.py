"""قص تسجيل سورة يدويًا بين نسبة بداية ونهاية (نسخة صوتية m4a)."""
import json
import subprocess
from pathlib import Path

from autovideo import config

BASE = Path(config.BASE)
AUDIO = BASE / "work/quran_manual/audio"
OUT = BASE / "work/quran_manual/edited"
SETTINGS = BASE / "quran_manual_settings.json"


def main(input_fn=input, runner=subprocess.run, audio_dir=None, out_dir=None,
         settings=None, log=print):
    audio_dir = Path(audio_dir or AUDIO)
    out_dir = Path(out_dir or OUT)
    settings = Path(settings or SETTINGS)

    files = sorted(audio_dir.glob("*.mp3"))
    if not files:
        raise SystemExit("لا توجد تسجيلات محفوظة.")

    log("التسجيلات المتاحة:")
    for i, f in enumerate(files, 1):
        log("%d) %s" % (i, f.stem))

    choice = input_fn("اختر رقم السورة: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(files):
        raise SystemExit("اختيار غير صحيح.")

    src = files[int(choice) - 1]
    cfg = json.loads(settings.read_text(encoding="utf-8"))
    start_pct = float(cfg["start"])
    end_pct = float(cfg["end"])

    if not 0 <= start_pct < end_pct <= 100:
        raise SystemExit("إعدادات المؤشرين غير صحيحة.")

    probe = runner(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", str(src)],
                   check=True, capture_output=True, text=True)
    duration = float(probe.stdout.strip())
    start = duration * start_pct / 100
    end = duration * end_pct / 100
    length = end - start

    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / ("%s_cut_%g-%g.m4a" % (src.stem, start_pct, end_pct))

    if dest.exists():
        raise SystemExit("الملف موجود بالفعل ولن يتم استبداله:\n%s" % dest)

    log("\nالمدة الأصلية: %.2f ثانية" % duration)
    log("بداية القص: %.2f ثانية" % start)
    log("نهاية القص: %.2f ثانية" % end)
    log("مدة النسخة: %.2f ثانية" % length)
    log("الملف الناتج: %s" % dest)

    confirm = input_fn("\nاكتب نعم لتنفيذ القص: ").strip()
    if confirm != "نعم":
        raise SystemExit("تم الإلغاء دون إنشاء ملف.")

    runner(["ffmpeg", "-nostdin", "-hide_banner", "-y",
            "-ss", "%.6f" % start, "-i", str(src),
            "-t", "%.6f" % length, "-vn",
            "-c:a", "aac", "-b:a", "128k", str(dest)], check=True)

    log("\nتم إنشاء النسخة الصوتية:")
    log(str(dest))
    return str(dest)


if __name__ == "__main__":
    main()
