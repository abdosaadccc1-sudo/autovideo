import os, json, requests, urllib.parse, re, time, subprocess, shutil
from concurrent.futures import ThreadPoolExecutor

WORK = "work"
os.makedirs(WORK, exist_ok=True)

def clean_arabic(text):
    return re.sub(r'[\u064B-\u0652]', '', text).strip()

def generate_ai_image(i, text):
    # ترجمة النص لكلمات مفتاحية إنجليزية دقيقة
    prompt = " ".join(clean_arabic(text).split()[:10])
    # إضافة كلمات لضمان جودة سينمائية
    full_prompt = f"cinematic documentary, {prompt}, highly detailed, 8k, photorealistic"
    encoded_prompt = urllib.parse.quote(full_prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=1280&height=720&nologo=true&model=flux"
    
    for attempt in range(3):
        try:
            print(f"🎨 المشهد {i}: محاولة توليد صورة ({attempt+1})...")
            r = requests.get(url, timeout=180)
            if r.ok and len(r.content) > 20000:
                with open(f"{WORK}/{i}.jpg", "wb") as f:
                    f.write(r.content)
                print(f"✅ المشهد {i}: تم التوليد بنجاح")
                return True
        except Exception as e:
            pass
        time.sleep(5)
    
    print(f"❌ المشهد {i}: فشل التوليد، هنستخدم خلفية سوداء احتياطية")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=1280x720:d=1", "-frames:v", "1", f"{WORK}/{i}.jpg"], check=True)
    return False

def get_dur(path):
    try:
        return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).decode().strip())
    except Exception:
        return 0.0

print("⏳ جاري توليد الصور بالذكاء الاصطناعي (واحد ورا التاني عشان السيرفر)...")
for i in range(10):
    txt_p = f"{WORK}/{i}.txt"
    if not os.path.exists(txt_p): continue
    with open(txt_p, encoding="utf-8") as f:
        text = f.read().strip()
    generate_ai_image(i, text)
    time.sleep(2) # استراحة بسيطة للسيرفر

print("\n⏳ جاري بناء المشاهد مع حركة الزوم...")
segs = []
for i in range(10):
    mp3 = f"{WORK}/{i}.mp3"
    jpg = f"{WORK}/{i}.jpg"
    out = f"{WORK}/{i}_final.mp4"

    if not os.path.exists(mp3) or not os.path.exists(jpg):
        print(f"⚠️ المشهد {i}: ناقص ميديا")
        continue

    dur = get_dur(mp3)
    if dur < 0.5:
        print(f"⚠️ المشهد {i}: الصوت قصير جداً")
        continue

    frames = int(dur * 25) + 1
    motion = "z='min(zoom+0.0015,1.5)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    vf = f"scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,zoompan={motion}:d={frames}:s=1280x720:fps=25,setsar=1,format=yuv420p"
    
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", jpg, "-i", mp3,
        "-t", "%.3f" % dur, "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "25",
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
        "-map", "0:v", "-map", "1:a", "-shortest", out
    ]
    subprocess.run(cmd, check=True)
    segs.append(out)
    print(f"✅ المشهد {i}: تم بناؤه ({dur:.1f} ثانية)")

if segs:
    print("\n⏳ جاري الدمج النهائي...")
    lst = f"{WORK}/final_list.txt"
    with open(lst, "w") as f:
        for s in segs: f.write(f"file '{os.path.abspath(s)}'\n")
    
    final_out = f"{WORK}/final_ai.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", final_out], check=True)
    
    # مراجعة الفيديو النهائي (تدقيق)
    vdur = get_dur(final_out)
    print(f"🔍 التدقيق: طول الفيديو {vdur:.1f} ثانية. الحجم: {os.path.getsize(final_out) // 1024 // 1024} ميجا")
    
    dest = os.path.expanduser("~/storage/downloads/أسرار_المحيطات_AI_نهائي.mp4")
    shutil.copy(final_out, dest)
    print(f"\n🎉 تم إنشاء الفيديو النهائي بنجاح: {dest}")
else:
    print("❌ فشل إنشاء الفيديو.")
