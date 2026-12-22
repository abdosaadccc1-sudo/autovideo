import os
import shutil

print("⏳ جاري البحث عن ملف client_secrets.json في ذاكرة الهاتف...")
found_files = []

# البحث في مجلد المشروع، ومجلدات التحميل، والمستندات
search_paths = [
    os.path.expanduser('~/autovideo'),
    os.path.expanduser('~/storage/downloads'),
    os.path.expanduser('~/storage/shared/Download'),
    os.path.expanduser('~/storage/shared/Documents')
]

for path in search_paths:
    if os.path.exists(path):
        for root, dirs, files in os.walk(path):
            for file in files:
                if 'client_secret' in file.lower() and file.endswith('.json'):
                    found_files.append(os.path.join(root, file))

if found_files:
    print(f"✅ تم العثور على الملف: {found_files[0]}")
    shutil.copy(found_files[0], os.path.expanduser('~/autovideo/client_secrets.json'))
    print("✅ تم نسخ الملف للمشروع بنجاح! يوتيوب جاهز.")
else:
    print("❌ لم يتم العثور على الملف في هاتفك. يجب تحميله من Google Cloud.")
