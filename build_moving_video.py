import os, json, requests, subprocess, time, shutil

WORK = "work"
CFG = json.load(open("config.json", encoding="utf-8"))
PIXABAY_KEY = CFG.get("pixabay_key")

QUERIES = [
    "ocean underwater", "deep sea dark", "underwater sunlight", 
    "jellyfish ocean", "coral reef", "sunken ship",
    "whale ocean", "submarine", "ocean waves", "waterfall"
]

def get_video(i, query):
    url = "https://pixabay.com/api/videos/"
    params = {"key": PIXABAY_KEY, "q": query, "per_page": 3, "safesearch": "true"}
    try:
        print(f"🎥 المشهد {i}: جاري البحث عن فيديو '{query}'...")
        r = requests.get(url, params=params, timeout=30)
        hits = r.json().get("hits", []) if r.ok else []
        if hits:
            vids = hits[0].get("videos", {})
            vid_url = (vids.get("medium") or vids.get("large") or {}).get("url")
            if vid_url:
                r_vid = requests.get(vid_url, stream=True, timeout=60)
                if r_vid.ok:
                    with open(f"{WORK}/{i}_src.mp4", "wb") as f:
                        for chunk in r_vid.iter_content(chunk_size=8192): f.write(chunk)
                    return True
    except Exception as e:
        print(f"❌ خطأ: {e}")
    return False

print("⏳ جاري جلب فيديوهات متحركة حقيقية...")
for i in range(10):
    q = QUERIES[i] if i < len(QUERIES) else "ocean"
    get_video(i, q)

print("\n⏳ جاري بناء المشاهد ودمج الصوت...")
segs = []
for i in range(10):
    mp3 = f"{WORK}/{i}.mp3"
    src = f"{WORK}/{i}_src.mp4"
    out = f"{WORK}/{i}_final.mp4"

    if not os.path.exists(mp3) or not os.path.exists(src):
        print(f"⚠️ المشهد {i}: ناقص صوت أو فيديو.")
        continue

    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp3]).decode().strip())
    vf = "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,fps=25,setsar=1,format=yuv420p"
    
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", src, "-i", mp3,
           "-t", "%.3f" % dur, "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p", "-r", "25",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", out]
    subprocess.run(cmd, check=True)
    segs.append(out)
    print(f"✅ المشهد {i}: تم بناؤه كفيديو متحرك")

if segs:
    lst = f"{WORK}/final_list.txt"
    with open(lst, "w") as f:
        for s in segs: f.write(f"file '{os.path.abspath(s)}'\n")
    final_out = f"{WORK}/final_ready.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", final_out], check=True)
    
    dest = os.path.expanduser("~/storage/downloads/أسرار_المحيطات_فيديو_متحرك.mp4")
    shutil.copy(final_out, dest)
    print(f"\n🎉 تم إنشاء الفيديو المتحرك بنجاح: {dest}")
else:
    print("❌ فشل بناء الفيديو (مفيش مشاهد)")
