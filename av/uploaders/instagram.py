import requests
from auto_video_candidate import CFG, save as _save_state

def upload_instagram(job, video_path, st=None, save_callback=None):
    """يستخدم الدالة الآمنة من instagram_drive_uploader."""
    from instagram_drive_uploader import upload_instagram as _ig_upload
    return _ig_upload(job, video_path, st or {"job": job}, CFG,
                      save_callback=save_callback or ((lambda s: None) if st is None else _save_state))


def upload_instagram_photo(job, image_path, st=None, save_callback=None):
    """يرفع صورة على إنستجرام كبوست (يحتاج رابط عام مؤقت)."""
    ig_user_id = CFG.get("ig_user_id")
    # config.json بيستخدم fb_page_token. الاسم القديم page_token لسه مقبول.
    ig_token = CFG.get("fb_page_token") or CFG.get("page_token")
    if not ig_user_id or not ig_token:
        print("تخطي صورة إنستجرام: بيانات الحساب غير موجودة")
        return None
        
    # 1. نرفع الصورة على استضافة مؤقتة (محاولات + احتياطي)
    import time
    print("⏳ جاري رفع الصورة على سيرفر مؤقت لإنستجرام...")
    public_url, errs = None, []
    hosts = [("https://litterbox.catbox.moe/resources/internals/api.php", {"reqtype": "fileupload", "time": "72h"}, "fileToUpload"),
             ("https://0x0.st", {}, "file")]
    for url, data, field in hosts:
        try:
            with open(image_path, "rb") as fh:
                r_host = requests.post(url, data=data, files={field: fh}, timeout=60,
                                       headers={"User-Agent": "Mozilla/5.0"})
            t = r_host.text.strip()
            if r_host.ok and t.startswith("http"):
                public_url = t
                break
            errs.append("%s: %s %s" % (url.split("/")[2], r_host.status_code, t[:60]))
        except Exception as e:
            errs.append("%s: %s" % (url.split("/")[2], repr(e)[:60]))
        time.sleep(2)
    if not public_url:
        print("❌ فشل رفع الصورة لكل الاستضافات:", " | ".join(errs))
        return None

    # 2. نطلب من إنستجرام ينشئ حاوية للصورة
    version = str(CFG.get("ig_api_version") or "v20.0").strip()
    if not version.startswith("v"): version = "v" + version
    graph = "https://graph.facebook.com/" + version
    
    caption = job.get("quote_text", "حكمة اليوم") + "\n\n#تعلم_واكتشف"
    
    try:
        r_media = requests.post(f"{graph}/{ig_user_id}/media", data={
            "image_url": public_url,
            "caption": caption,
            "access_token": ig_token
        }, timeout=60)
        if not r_media.ok:
            print("❌ إنستجرام رفض إنشاء حاوية الصورة:", r_media.text[:150])
            return None
        creation_id = r_media.json().get("id")
        
        # 3. ننشر الحاوية
        import time
        time.sleep(3) # نستنى شوية عشان إنستجرام يجهز الصورة
        r_pub = requests.post(f"{graph}/{ig_user_id}/media_publish", data={
            "creation_id": creation_id,
            "access_token": ig_token
        }, timeout=60)
        if r_pub.ok:
            print("✅ Instagram quote photo published:", r_pub.json().get("id"))
            return r_pub.json().get("id")
        else:
            print("❌ إنستجرام رفض نشر الصورة:", r_pub.text[:150])
    except Exception as e:
        print("❌ Instagram photo upload error:", repr(e)[:100])
    return None
