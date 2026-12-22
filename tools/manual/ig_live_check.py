import sys, os, json
sys.path.append(os.path.expanduser('~/autovideo'))
import subprocess
import instagram_drive_uploader as ig

# 1. توليد فيديو جديد
subprocess.run(["python3", os.path.expanduser('~/autovideo/adhkar_reel_video.py'), "--cat", "1", "--dhikr", "1"], check=True)

# 2. إيجاد آخر فيديو
v = os.path.expanduser('~/storage/downloads/Adhkar/')
vids = sorted([f for f in os.listdir(v) if f.endswith('.mp4')], key=lambda x: os.path.getmtime(os.path.join(v, x)))
latest = os.path.join(v, vids[-1])
print("Latest video:", latest)

# 3. محاولة الرفع على إنستجرام مع طباعة الخطأ الحقيقي
cfg = json.load(open(os.path.expanduser('~/autovideo/config.json')))
try:
    result = ig.upload_instagram({'title': 'test', 'description': 'test'}, latest, {}, cfg)
    print("✅ IG SUCCESS:", result)
except Exception as e:
    print("❌ IG FAILED:", type(e).__name__)
    print("REASON:", str(e)[:800])
