#!/usr/bin/env python3
import os, sys, json, time, fcntl
import alerts

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import quote_gen
import uploaders

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def main():
    lock_file = os.path.join(BASE, ".quote_lock")
    try:
        lock = open(lock_file, "w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("⚠️ فيه عملية توليد حكم شغالة بالفعل.")
        return

    log("⏳ جاري توليد الحكمة...")
    # ممكن نغير الموضوع ده عشوائياً أو نخليه ثابت
    topic = "الحياة والنجاح والصبر"
    quote = quote_gen._get_quote(topic)
    log(f"📝 الحكمة: {quote}")
    
    out_dir = os.path.join(BASE, "work", "quotes")
    os.makedirs(out_dir, exist_ok=True)
    img_path = os.path.join(out_dir, f"quote_{int(time.time())}.jpg")
    
    log("🎨 جاري رسم الصورة...")
    try:
        quote_gen.make_image(quote, img_path)
    except Exception as e:
        log(f"❌ فشل رسم الصورة: {e}")
        try:
            alerts.alert("❌ فشل رسم الحكمة", str(e)[:200])
        except Exception:
            pass
        sys.exit(1)
    try:
        import brand
        brand.stamp(img_path)
    except Exception as e:
        log(f"⚠️ فشل ختم الهوية: {e}")
    
    job = {"quote_text": quote, "title": "حكمة اليوم"}
    
    cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
    
    fb_ok = False
    ig_ok = False
    
    if cfg.get("upload_facebook"):
        log("📤 جاري الرفع على فيسبوك...")
        fb_id = uploaders.upload_facebook_photo(job, img_path)
        fb_ok = bool(fb_id)
        
    if cfg.get("upload_instagram"):
        log("📤 جاري الرفع على إنستجرام...")
        ig_id = uploaders.upload_instagram_photo(job, img_path)
        ig_ok = bool(ig_id)
        
    # تسجيل في الـ History
    try:
        hist_path = os.path.join(BASE, "history.json")
        if os.path.exists(hist_path):
            hist = json.load(open(hist_path, encoding="utf-8"))
        else:
            hist = []
        
        rec = {
            "id": int(time.time() * 1000),
            "date": time.strftime("%Y-%m-%d %H:%M"),
            "title": f"حكمة: {quote[:30]}...",
            "topic": "حكمة وأقوال",
            "type": "quote",
            "image_path": img_path,
            "fb": "ok" if fb_ok else None,
            "ig": "ok" if ig_ok else None,
            "want": {"fb": cfg.get("upload_facebook", False), "ig": cfg.get("upload_instagram", False)},
            "saved": img_path
        }
        hist.append(rec)
        tmp = hist_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(hist[-300:], f, ensure_ascii=False)
        os.replace(tmp, hist_path)
        log("✅ تم تسجيل الحكمة في السجل.")
    except Exception as e:
        log(f"⚠️ فشل تسجيل الحكمة في السجل: {e}")

    want_fb = bool(cfg.get("upload_facebook"))
    want_ig = bool(cfg.get("upload_instagram"))
    failed = []
    if want_fb and not fb_ok: failed.append("فيسبوك")
    if want_ig and not ig_ok: failed.append("إنستجرام")
    if failed:
        log("❌ فشل النشر على: " + " + ".join(failed))
        try:
            alerts.alert("❌ فشل نشر الحكمة", "فشل على: " + " + ".join(failed))
        except Exception:
            pass
        sys.exit(1)
    log("✅ تمت العملية بنجاح.")

if __name__ == "__main__":
    main()
