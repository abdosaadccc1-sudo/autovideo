import json, os, requests, getpass

d = os.path.expanduser('~/autovideo')
config_path = os.path.join(d, 'config.json')
cfg = json.load(open(config_path))

app_id = cfg.get('fb_app_id')
app_secret = cfg.get('fb_app_secret')

if not app_id or not app_secret:
    print("❌ تأكد من وجود App ID و App Secret في الإعدادات.")
else:
    print("👇 الصق توكن المستخدم (User Token) اللي نسخته من فوق في Graph API Explorer:")
    short_user_token = getpass.getpass("User Token: ").strip()
    
    print("\n⏳ جاري تحويل التوكن إلى توكن طويل المدى...")
    # تحويل توكن المستخدم القصير إلى طويل
    url = f"https://graph.facebook.com/v20.0/oauth/access_token"
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_user_token
    }
    r = requests.get(url, params=params).json()
    
    if 'access_token' in r:
        long_user_token = r['access_token']
        print("✅ تم جلب توكن المستخدم طويل المدى.")
        
        # جلب الصفحات باستخدام التوكن الطويل
        pages_r = requests.get("https://graph.facebook.com/v20.0/me/accounts", params={"access_token": long_user_token}).json()
        
        if 'data' in pages_r and len(pages_r['data']) > 0:
            page_id = cfg.get('page_id')
            target_page = next((p for p in pages_r['data'] if str(p['id']) == str(page_id)), pages_r['data'][0])
            
            cfg['page_token'] = target_page['access_token']
            json.dump(cfg, open(config_path, 'w', encoding='utf-8'), indent=4, ensure_ascii=False)
            
            print(f"🎉 SUCCESS: تم حفظ توكن فيسبوك طويل المدى لصفحة ({target_page['name']}) بنجاح! صالح لمدة 60 يوماً.")
        else:
            print("❌ لم يتم العثور على صفحات. تأكد من أن توكن المستخدم يملك صلاحية pages_show_list.")
    else:
        print(f"❌ فشل تحويل التوكن: {r}")
