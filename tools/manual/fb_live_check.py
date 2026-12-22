import json, os, requests, glob

print("⏳ جاري اختبار فيسبوك...")
cfg = json.load(open(os.path.expanduser('~/autovideo/config.json')))
page_token = cfg.get("page_token")
page_id = cfg.get("page_id")

if not page_token or not page_id:
    print("❌ التوكن أو رقم الصفحة ناقصين في الإعدادات!")
else:
    # بنجيب أي فيديو موجود عشان نختبر بيه
    adhkar_dir = os.path.expanduser("~/storage/downloads/Adhkar")
    vids = glob.glob(os.path.join(adhkar_dir, "*.mp4"))
    if not vids:
        print("❌ مفيش فيديوهات في المجلد للاختبار.")
    else:
        latest_video = max(vids, key=os.path.getmtime)
        print(f"▶️ بنجرب نرفع الفيديو: {os.path.basename(latest_video)}")
        
        url = f"https://graph.facebook.com/v20.0/{page_id}/videos"
        try:
            with open(latest_video, 'rb') as f:
                files = {'file': f}
                data = {'description': 'Test', 'access_token': page_token}
                r = requests.post(url, files=files, data=data)
            
            print(f"\nرد فيسبوك (كود {r.status_code}):")
            print(r.text)
        except Exception as e:
            print("❌ إيرور:", e)
