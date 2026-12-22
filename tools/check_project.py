import os
import json
import subprocess
import sys
import importlib.util

BASE = os.path.dirname(os.path.abspath(__file__))
OK = "✅"
ERR = "❌"
WARN = "⚠️"

def check_cmd(cmd, name):
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5)
        print(f"{OK} {name}")
        return True
    except Exception:
        print(f"{ERR} {name} غير مثبت أو مش شغال")
        return False

def check_py_module(mod_name):
    if importlib.util.find_spec(mod_name) is not None:
        print(f"{OK} مكتبة بايثون: {mod_name}")
    else:
        print(f"{ERR} مكتبة بايثون: {mod_name} (ناقصة)")

def check_file(name, required=True):
    if os.path.exists(os.path.join(BASE, name)):
        print(f"{OK} ملف موجود: {name}")
    else:
        if required:
            print(f"{ERR} ملف مفقود: {name}")
        else:
            print(f"{WARN} ملف اختياري مفقود: {name}")

def check_syntax():
    bad = False
    for f in os.listdir(BASE):
        if f.endswith(".py"):
            path = os.path.join(BASE, f)
            try:
                subprocess.run([sys.executable, "-m", "py_compile", path], check=True, stderr=subprocess.DEVNULL)
            except subprocess.CalledProcessError:
                print(f"{ERR} خطأ برمجي في: {f}")
                bad = True
    if not bad:
        print(f"{OK} كل ملفات بايثون سليمة برمجياً")

def check_json():
    for f in ["config.json", "state.json", "custom_settings.json"]:
        path = os.path.join(BASE, f)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    json.load(fh)
                print(f"{OK} ملف JSON سليم: {f}")
            except Exception as e:
                print(f"{ERR} ملف JSON تالف: {f} - {e}")

def check_cfg_keys():
    path = os.path.join(BASE, "config.json")
    if not os.path.exists(path): return
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    keys = ["gemini_key", "yt_client_id", "yt_client_secret", "yt_refresh_token", "voice", "tts_rate", "shot_len", "tashkeel_mode"]
    for k in keys:
        if k in cfg and cfg[k]:
            print(f"{OK} إعداد موجود: {k}")
        else:
            print(f"{WARN} إعداد مفقود أو فارغ: {k}")

print("===================================")
print("🔍 جاري فحص مشروع AutoVideo...")
print("===================================\n")

print("--- الأدوات الأساسية ---")
check_cmd(["ffmpeg", "-version"], "ffmpeg")
check_cmd(["ffprobe", "-version"], "ffprobe")
check_cmd(["edge-tts", "--help"], "edge-tts")

print("\n--- مكتبات بايثون ---")
for lib in ["requests", "PIL", "arabic_reshaper", "edge_tts"]:
    check_py_module(lib)

print("\n--- الملفات المطلوبة ---")
for f in ["auto_video.py", "panel.py", "config.json", "music.mp3", "intro.mp4", "font.ttf"]:
    check_file(f, required=True)

print("\n--- ملفات المؤثرات الصوتية (SFX) ---")
for f in ["boom.wav", "heartbeat.wav", "riser.wav", "shimmer.wav", "wind.wav"]:
    check_file(os.path.join("sfx", f), required=False)

print("\n--- صحة ملفات بايثون (Syntax) ---")
check_syntax()

print("\n--- صحة ملفات JSON ---")
check_json()

print("\n--- إعدادات config.json ---")
check_cfg_keys()

print("\n===================================")
print("🏁 انتهى الفحص! راجع الأخطاء بالأحمر فوق.")
print("===================================")
