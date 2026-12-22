#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys, hashlib, subprocess, datetime, shutil
import media_licenses

BASE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(BASE, "assets/adhkar_cc0/background_cc0.jpg")
AUD = os.path.join(BASE, "assets/adhkar_cc0/surah_al_asr_cc0.m4a")
IMG_HASH = "00f1c70985868957398bb6317bc90e513bb58b5d"
AUD_HASH = "fea6875e1ba043b7b46ed7c0d99406198451ff4a4287026a475b4a46ad890529"
IMG_URL = "https://upload.wikimedia.org/wikipedia/commons/7/77/Peaceful_Lake_Landscape_with_Lush_Greenery.jpg"
IMG_PAGE = "https://commons.wikimedia.org/wiki/File:Peaceful_Lake_Landscape_with_Lush_Greenery.jpg"
AUD_URL = "https://copyright-free-sadaqah.github.io/Surah/103.%20Al%20Asr.mp3"
AUD_LICENSE = "https://copyright-free-sadaqah.github.io/"
DURATION = 30.0
SILENCE = 4.764989

def sha(path):
    h = hashlib.sha256() if path == AUD else hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024*1024), b""):
            h.update(b)
    return h.hexdigest()

def probe(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ], text=True).strip())

def main():
    for p in (IMG, AUD):
        if not os.path.isfile(p):
            raise RuntimeError("ملف المصدر غير موجود: " + p)
    if sha(IMG) != IMG_HASH or sha(AUD) != AUD_HASH:
        raise RuntimeError("فشل التحقق من SHA؛ أوقف الإنشاء")
    srcdur = probe(AUD)
    if abs(srcdur - 25.235011) > 0.03:
        raise RuntimeError("مدة التلاوة تغيرت؛ أوقف الإنشاء")
    os.makedirs(os.path.join(BASE, "work/adhkar_cc0"), exist_ok=True)
    outdir = os.path.expanduser("~/storage/downloads/Adhkar")
    os.makedirs(outdir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    temp = os.path.join(BASE, "work/adhkar_cc0", "test_" + stamp + ".mp4")
    output = os.path.join(outdir, "adhkar_asr_" + stamp + ".mp4")
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-loop", "1", "-framerate", "25", "-i", IMG, "-i", AUD,
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,format=yuv420p",
        "-af", "apad=pad_dur=4.764989,atrim=duration=30,asetpts=PTS-STARTPTS",
        "-t", "30", "-r", "25",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        temp
    ]
    subprocess.run(cmd, check=True)
    dur = probe(temp)
    if abs(dur - 30.0) > 0.10:
        raise RuntimeError("مدة الفيديو ليست 30 ثانية: %.3f" % dur)
    subprocess.run(["ffmpeg", "-v", "error", "-i", temp, "-f", "null", "-"], check=True)
    staging = output + ".part"
    shutil.copy2(temp, staging)
    os.replace(staging, output)

    vid = "adhkar_" + stamp
    media_licenses.record_asset(vid, {
        "provider": "Wikimedia Commons",
        "source_id": "Peaceful Lake Landscape with Lush Greenery",
        "source_url": IMG_PAGE,
        "download_url": IMG_URL,
        "role": "background_image",
        "license_name": "CC0 1.0 Universal",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "license_status": "verified",
        "sha1": IMG_HASH
    })
    media_licenses.record_asset(vid, {
        "provider": "Copyright Free Sadaqah",
        "source_id": "103. Al Asr.mp3",
        "source_url": AUD_URL,
        "license_name": "CC0 1.0 Universal",
        "license_url": AUD_LICENSE,
        "license_status": "verified",
        "role": "quran_recitation",
        "surah": "Al-Asr",
        "sha256": AUD_HASH,
        "source_duration": srcdur,
        "silence_added_seconds": SILENCE
    })
    media_licenses.finalize_video(vid, {
        "content_type": "adhkar_reel",
        "title": "سورة العصر",
        "duration_seconds": 30,
        "resolution": "1080x1920",
        "fps": 25,
        "audio_policy": "Full recitation; trailing silence only; no music or effects",
        "output_path": output,
        "publishing": "not_attempted"
    })
    print("RESULT: LOCAL VIDEO CREATED")
    print("VIDEO:", output)
    print("DURATION:", round(dur, 3))
    print("SOURCE_AUDIO:", round(srcdur, 3))
    print("TRAILING_SILENCE:", SILENCE)
    print("LEDGER:", vid)
    print("UPLOAD: NOT ATTEMPTED")

if __name__ == "__main__":
    main()
