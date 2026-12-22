import os
import subprocess

def _dur(path):
    try:
        out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                       "format=duration", "-of", "csv=p=0", path])
        return float(out.strip())
    except Exception:
        return 0.0

def make_clip_shots(work, i, vw, vh, fps, subf, shot_len=8.0, xfade=0.5):
    work = os.path.abspath(work)
    mp3 = "%s/%d.mp3" % (work, i)
    out = "%s/%d.mp4" % (work, i)
    src_video = "%s/%d_src.mp4" % (work, i)

    if os.path.exists(out) and os.path.getsize(out) > 10000:
        return out

    d = _dur(mp3) + 0.4
    if d < 0.5:
        raise FileNotFoundError(f"audio for scene {i+1} is empty")

    imgs = [p for p in ("%s/%d.jpg" % (work, i), "%s/%d_b.jpg" % (work, i), "%s/%d_c.jpg" % (work, i))
            if os.path.exists(p) and os.path.getsize(p) > 5000]

    use_video = os.path.exists(src_video) and os.path.getsize(src_video) > 10000

    if use_video:
        print(f"🎬 Scene {i+1}: using stock video")
        # بنجيب طول فيديو الستوك الأصلي
        src_d = _dur(src_video)
        
        vf = f"scale={vw}:{vh}:force_original_aspect_ratio=increase,crop={vw}:{vh},fps={fps},setsar=1,format=yuv420p"
        
        # لو الفيديو الستوك أقصر من الصوت، هنعمله لوب. لو أطول، هنقص منه.
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
        if src_d < d:
            cmd += ["-stream_loop", "-1", "-i", src_video]
        else:
            cmd += ["-i", src_video]
            
        cmd += ["-i", mp3, "-t", "%.3f" % d, "-vf", vf,
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps),
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out]
        subprocess.run(cmd, check=True)
        return out

    elif imgs:
        print(f"🖼️ Scene {i+1}: using image with zoom")
        img = imgs[0]
        frames = int(d * fps) + 1
        motion = f"z='min(zoom+0.0012,1.3)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        vf = (
            f"[0:v]scale={vw}:{vh}:force_original_aspect_ratio=increase,"
            f"crop={vw}:{vh},"
            f"zoompan={motion}:d={frames}:s={vw}x{vh}:fps={fps},"
            "setsar=1,format=yuv420p[v]"
        )
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
               "-loop", "1", "-i", img, "-i", mp3,
               "-t", "%.3f" % d,
               "-filter_complex", vf, "-map", "[v]", "-map", "1:a:0",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps),
               "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out]
        subprocess.run(cmd, check=True)
        return out
    else:
        raise FileNotFoundError(f"no media for scene {i+1}")
