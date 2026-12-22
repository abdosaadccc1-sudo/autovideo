#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, json, random, subprocess, argparse, datetime, shutil
import adhkar_reel

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "custom_audio.mp3")

def probe_duration(path):
    r = subprocess.run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def wrap_text_for_image(text, max_chars=28):
    words = text.split()
    lines = []
    current_line = ""
    for word in words:
        if len(current_line) + len(word) <= max_chars:
            current_line += word + " "
        else:
            if current_line.strip():
                lines.append(current_line.strip())
            current_line = word + " "
    if current_line.strip():
        lines.append(current_line.strip())
    return "\n".join(lines)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cat", type=int, required=True)
    p.add_argument("--dhikr", type=int)
    args = p.parse_args()

    pass

    with open(os.path.join(BASE, "adhkar_raw_1.json"), encoding="utf-8") as f:
        data = json.load(f)

    if not 0 <= args.cat < len(data):
        raise ValueError("رقم التصنيف غير صحيح")

    cat = data[args.cat]
    items = cat.get("array", [])
    if args.dhikr is not None:
        items = [x for x in items if x.get("id") == args.dhikr]
    if not items:
        raise ValueError("لا يوجد ذكر مطابق")

    item = random.choice(items)
    audio, speed = AUDIO, "atempo=1.25"
    if args.cat != 1:
        import urllib.request, urllib.parse, adhkar_api
        src = item.get("audio") or cat.get("audio")
        if not src:
            raise ValueError("مفيش تسجيل صوتي للنوع ده")
        os.makedirs(os.path.join(BASE, "work"), exist_ok=True)
        audio, speed = os.path.join(BASE, "work", "adhkar_audio.mp3"), "anull"
        req = urllib.request.Request(adhkar_api.AUDIO_BASE + urllib.parse.quote(src), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(audio, "wb") as f:
            f.write(r.read())
        print("AUDIO_SOURCE:", "الذكر نفسه" if item.get("audio") else "تسجيل النوع كله")
    duration = probe_duration(audio)

    work = os.path.join(BASE, "work", "adhkar_reel")
    outdir = os.path.expanduser("~/storage/downloads/Adhkar")
    os.makedirs(work, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)

    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    image = os.path.join(work, "still_" + stamp + ".png")
    output = os.path.join(outdir, "adhkar_" + stamp + ".mp4")

    # الصوت طويل ويضم مجموعة أذكار؛ لا ننسبه إلى ذكر واحد بعينه
    lines, font_size = adhkar_reel.make_image(
        cat["category"], wrap_text_for_image(item["text"]), item.get("count", 1), image
    )

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-loop", "1", "-framerate", "25", "-i", image,
        "-i", audio,
        "-map", "0:v:0", "-map", "1:a:0",
        "-t", str(duration),
        "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-r", "25",
        "-filter:a", speed, "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart",
        output
    ]
    subprocess.run(cmd, check=True)

    if not os.path.isfile(output) or os.path.getsize(output) < 10000:
        raise RuntimeError("فشل التحقق من ملف الفيديو")
    img_out = os.path.join(outdir, "adhkar_" + stamp + ".png")
    shutil.copy2(image, img_out)

    print("VIDEO:", output)
    print("CATEGORY:", cat["category"])
    print("DHIKR_ID:", item["id"])
    print("TEXT_CHARS:", len(wrap_text_for_image(item["text"])))
    print("TEXT_LINES:", lines)
    print("FONT_SIZE:", font_size)
    print("AUDIO_DURATION:", round(duration, 3))
    print("VIDEO_SIZE:", os.path.getsize(output))
    print("PUBLISHING: DISABLED")

if __name__ == "__main__":
    main()