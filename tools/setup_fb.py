import json, os, requests, urllib.parse

cfg_file = os.path.expanduser("~/autovideo/config.json")
try:
    cfg = json.load(open(cfg_file, encoding="utf-8"))
except:
    cfg = {}

app_id = "1330106899248582"
app_secret = json.load(open(cfg_file, encoding="utf-8")).get("fb_app_secret") or input("App Secret: ").strip()
# الرابط الجديد اللي أنت حفظته في إعدادات فيسبوك
redirect_uri = "https://example.com/" 

url = "https://www.facebook.com/v20.0/dialog/oauth?" + urllib.parse.urlencode({
    "client_id": app_id,
    "redirect_uri": redirect_uri,
    "response_type": "code",
    "scope": "pages_show_list,pages_read_engagement,pages_manage_posts"
})

print("\n👇 انسخ اللينك ده وافتحه في المتصفح، ووافق على الصلاحيات:")
print(url)
print("\nبعد الموافقة، هتفتح صفحة (Example Domain)، انسخ الكود (AQB...) من شريط العنوان.")

code = input("\n3. الصق الكود (code) هنا واضغط Enter: ").strip()

print("\n⏳ جاري استخراج التوكن...")

r1 = requests.get("https://graph.facebook.com/v20.0/oauth/access_token", params={
    "client_id": app_id, "redirect_uri": redirect_uri,
    "client_secret": app_secret, "code": code
})
if not r1.ok:
    print("❌ فشل استخراج التوكن:", r1.text)
    exit()
user_token = r1.json().get("access_token")

r2 = requests.get("https://graph.facebook.com/v20.0/oauth/access_token", params={
    "grant_type": "fb_exchange_token", "client_id": app_id,
    "client_secret": app_secret, "fb_exchange_token": user_token
})
if r2.ok:
    user_token = r2.json().get("access_token")

r3 = requests.get("https://graph.facebook.com/v20.0/me/accounts", params={"access_token": user_token})
if not r3.ok:
    print("❌ فشل جلب الصفحات:", r3.text)
    exit()

pages = r3.json().get("data", [])
if not pages:
    print("⚠️ مفيش صفحات. تأكد إنك أدمن الصفحة.")
    exit()

print("\nالصفحات المتاحة:")
for i, p in enumerate(pages):
    print(f"{i+1}. {p['name']} (ID: {p['id']})")

try:
    idx = 0 if len(pages) == 1 else int(input(f"\nاكتب رقم صفحتك (1-{len(pages)}) واضغط Enter: ")) - 1
    chosen = pages[idx]
except:
    chosen = pages[0]

cfg["fb_app_id"] = app_id
cfg["fb_app_secret"] = app_secret
cfg["fb_page_id"] = chosen["id"]
cfg["fb_page_token"] = chosen["access_token"]
json.dump(cfg, open(cfg_file, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

print(f"\n✅ تم بنجاح! تم حفظ صفحة: {chosen['name']}")
print("🎉 المشروع خلص وجاهز للرفع التلقائي.")
