import json
import os
import requests

d = os.path.expanduser('~/autovideo')
cfg = json.load(open(d + '/config.json'))

app_id = cfg.get('fb_app_id')
app_secret = cfg.get('fb_app_secret') or cfg.get('app_secret')
short_token = cfg.get('page_token')

if not app_id or not app_secret or not short_token:
    print("❌ تأكد من وجود fb_app_id و fb_app_secret في config.json")
else:
    print("⏳ جاري تحويل التوكن إلى توكن طويل المدى...")
    # 1. تحويل توكن المستخدم لطويل المدى
    url = "https://graph.facebook.com/v20.0/oauth/access_token"
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_token
    }
    r = requests.get(url, params=params).json()
    
    if 'access_token' in r:
        long_user_token = r['access_token']
        print("✅ تم جلب توكن المستخدم طويل المدى.")
        
        # 2. جلب توكن الصفحة طويل المدى
        pages_url = "https://graph.facebook.com/v20.0/me/accounts"
        pages_r = requests.get(pages_url, params={"access_token": long_user_token}).json()
        
        if 'data' in pages_r and len(pages_r['data']) > 0:
            # بناخد أول صفحة أو الصفحة اللي ID بتاعها معانا
            page_id = cfg.get('page_id')
            target_page = next((p for p in pages_r['data'] if str(p['id']) == str(page_id)), pages_r['data'][0])
            
            long_page_token = target_page['access_token']
            cfg['page_token'] = long_page_token
            
            # حفظ في الإعدادات
            open(d + '/config.json', 'w').write(json.dumps(cfg, indent=4))
            print(f"🎉 SUCCESS: تم حفظ التوكن طويل المدى لصفحة ({target_page['name']}) بنجاح!")
            print("هذا التوكن صالح لمدة 60 يوماً.")
        else:
            print("❌ لم يتم العثور على صفحات.")
    else:
        print("❌ فشل التحويل:", r)
