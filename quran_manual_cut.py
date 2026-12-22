#!/usr/bin/env python3
import json
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
AUDIO = BASE / "work/quran_manual/audio"
OUT = BASE / "work/quran_manual/edited"
SETTINGS = BASE / "quran_manual_settings.json"

def main():
    files = sorted(AUDIO.glob("*.mp3"))
    if not files:
        raise SystemExit("لا توجد تسجيلات محفوظة.")

    print("التسجيلات المتاحة:")
    for i, f in enumerate(files, 1):
        print(f"{i}) {f.stem}")

    choice = input("اختر رقم السورة: ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(files):
        raise SystemExit("اختيار غير صحيح.")

    src = files[int(choice) - 1]
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    start_pct = float(settings["start"])
    end_pct = float(settings["end"])

    if not 0 <= start_pct < end_pct <= 100:
        raise SystemExit("إعدادات المؤشرين غير صحيحة.")

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(src)],
        check=True, capture_output=True, text=True
    )
    duration = float(probe.stdout.strip())
    start = duration * start_pct / 100
    end = duration * end_pct / 100
    length = end - start

    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{src.stem}_cut_{start_pct:g}-{end_pct:g}.m4a"

    if dest.exists():
        raise SystemExit(f"الملف موجود بالفعل ولن يتم استبداله:\n{dest}")

    print(f"\nالمدة الأصلية: {duration:.2f} ثانية")
    print(f"بداية القص: {start:.2f} ثانية")
    print(f"نهاية القص: {end:.2f} ثانية")
    print(f"مدة النسخة: {length:.2f} ثانية")
    print(f"الملف الناتج: {dest}")

    confirm = input("\nاكتب نعم لتنفيذ القص: ").strip()
    if confirm != "نعم":
        raise SystemExit("تم الإلغاء دون إنشاء ملف.")

    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-y",
        "-ss", f"{start:.6f}", "-i", str(src),
        "-t", f"{length:.6f}", "-vn",
        "-c:a", "aac", "-b:a", "128k",
        str(dest)
    ], check=True)

    print("\nتم إنشاء النسخة الصوتية:")
    print(dest)

if __name__ == "__main__":
    main()
