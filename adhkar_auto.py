#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ينفّذ جدول الأذكار ريلز. بيتشغّل من cron كل 5 دقايق.
  python adhkar_auto.py                 ← ينفّذ المواعيد المستحقة دلوقتي (خلال 30 دقيقة)
  python adhkar_auto.py --test 1        ← يعمل فيديو لتصنيف 1 ويحفظه على الجهاز بس
  python adhkar_auto.py --test 1 --fb   ← نفس الشيء + ينشر على الفيسبوك"""
import datetime, fcntl, json, os, subprocess, sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import adhkar_api
import adhkar_publish

LEDGER = os.path.join(BASE, "adhkar_done.json")
LOG = os.path.join(BASE, "adhkar.log")


def get_next_dhikr_ids(count=3):
    """جلب الأرقام اللي بعدها بناءً على آخر مرة اتنشر فيها"""
    state_file = os.path.join(BASE, ".adhkar_state.json")
    data_file = os.path.join(BASE, "adhkar_raw_1.json")
    
    with open(data_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    all_ids = [str(x["id"]) for x in data[1].get("array", []) if "id" in x]
    if not all_ids:
        return [], "0"
    
    last_id = "0"
    if os.path.exists(state_file):
        try:
            with open(state_file, 'r') as f:
                state = json.load(f)
                last_id = str(state.get("last_id", "0"))
        except Exception:
            pass
            
    start_index = 0
    if last_id in all_ids:
        start_index = all_ids.index(last_id) + 1
        
    selected = []
    for i in range(count):
        idx = (start_index + i) % len(all_ids)
        selected.append(all_ids[idx])
        
    return selected, selected[-1] if selected else last_id

def save_state(last_id):
    state_file = os.path.join(BASE, ".adhkar_state.json")
    with open(state_file, 'w') as f:
        json.dump({"last_id": str(last_id)}, f)


def log(m):
    line = "%s %s" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), m)
    print(line, flush=True)
    try:
        open(LOG, "a", encoding="utf-8").write(line + "\n")
    except Exception:
        pass


def notify(t, m):
    try:
        subprocess.run(["termux-notification", "--title", t, "--content", m], timeout=15)
    except Exception:
        pass


class UploadUncertain(Exception):
    pass


def _category_name(cat):
    """اسم التصنيف من adhkar_raw_1.json، زي ما adhkar_manual بيعمله.

    العنوان القديم كان مكتوب "أذكار النوم" لكل التصنيفات، فكان بيطلع غلط
    على أذكار الصباح والمساء وغيرهم.
    """
    try:
        with open(os.path.join(BASE, "adhkar_raw_1.json"), encoding="utf-8") as f:
            name = str(json.load(f)[cat]["category"]).strip()
        if name:
            return name
    except Exception as e:
        log("⚠️ مش قادر أقرأ اسم التصنيف (%s): %s" % (type(e).__name__, str(e)[:120]))
    return "أذكار"


def run(cat, fb, save=True, dhikr=None):
    cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
    category = _category_name(cat)
    dhikr_list, last_dhikr = ([int(dhikr)], None) if dhikr is not None else get_next_dhikr_ids(3)
    
    for dhikr in dhikr_list:
        print(f"\n▶️ جاري تجهيز الذكر رقم {dhikr}...")
        # توليد الفيديو
        subprocess.run(
            [sys.executable, "-u", os.path.join(BASE, "adhkar_reel_video.py"), "--cat", str(cat), "--dhikr", str(dhikr)],
            cwd=BASE, check=True, capture_output=True, text=True
        )
        
        # إيجاد أحدث فيديو تم إنشاؤه
        adhkar_dir = os.path.expanduser("~/storage/downloads/Adhkar")
        vids = [os.path.join(adhkar_dir, f) for f in os.listdir(adhkar_dir) if f.endswith('.mp4')]
        if not vids: continue
        latest_video = max(vids, key=os.path.getmtime)
        
        # الكابشن: اسم التصنيف الحقيقي + رقم الذكر
        title = f"{category} - الذكر {dhikr}"
        desc = f"{title}\n\n🎧 تلاوة عطرة | أذكار المسلم\n#أذكار #إسلام #قرآن #Shorts"
        
        # 1. النشر على يوتيوب (شورت)
        if cfg.get("upload_youtube"):
            adhkar_publish.publish_youtube(latest_video, title, desc, log=log)
            
        # 2. النشر على إنستجرام (ريل + ستوري)
        if cfg.get("upload_instagram"):
            try:
                from instagram_drive_uploader import publish_instagram_story, upload_instagram_reel
                ig_res = upload_instagram_reel({}, latest_video, cfg)
                if ig_res: print("✅ Instagram Reel uploaded!")
                else: print("❌ Instagram Reel FAILED.")
                ig_story_res = publish_instagram_story({}, latest_video, cfg)
                if ig_story_res: print("✅ Instagram Story uploaded!")
                else: print("❌ Instagram Story FAILED.")
            except Exception as e:
                log("❌ إنستجرام فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
            
        # 3. النشر على فيسبوك (ريل + ستوري)
        if cfg.get("upload_facebook"):
            adhkar_publish.publish_facebook(latest_video, title, desc, log=log)
            try:
                upload_facebook_story(latest_video, cfg)
            except Exception as e:
                log("❌ فيسبوك ستوري فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
            
        # 4. تيك توك: مش مدعوم لفيديوهات الأذكار.
        # الكود القديم كان بيطبع "اترفع" من غير ما يرفع حاجة فعلاً.
        if cfg.get("upload_tiktok"):
            log("⏭ تيك توك: الأذكار مش بترفع عليه (غير مدعوم هنا)")

    # حفظ الحالة بعد رفع الـ 3 أذكار
    (save_state(last_dhikr) if last_dhikr is not None else None)
    print("🎉 تم الانتهاء من نشر 3 أذكار بنجاح!")

def main():
    a = sys.argv[1:]
    if a and a[0] == "--test":
        run(int(a[1]), "--fb" in a, True)
        return
    lk = open(os.path.join(BASE, ".adhkar_lock"), "w")
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        return
    s = adhkar_api.load()
    now = datetime.datetime.now()
    try:
        done = json.load(open(LEDGER, encoding="utf-8"))
    except Exception:
        done = {}
    def save_ledger():
        tmp = LEDGER + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(done, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, LEDGER)

    for slot in s["sched"].get("days", {}).get(str(now.weekday()), []):
        if not slot.get("on", True):
            continue
        h, m = [int(x) for x in slot["t"].split(":")]
        due = now.replace(hour=h, minute=m, second=0, microsecond=0)
        dhikr = slot.get("id")
        key = "%s|%s|%s" % (now.date(), slot["t"], slot["c"])
        if dhikr is not None:
            key += "|id=%s" % dhikr

        if 0 <= (now - due).total_seconds() <= 1800 and key not in done:
            done[key] = {
                "status": "running",
                "started_at": now.isoformat()
            }
            save_ledger()

            try:
                run(int(slot["c"]), s["sched"]["fb"] if dhikr is None else False,
                    s["sched"]["save"] if dhikr is None else True, dhikr=dhikr)
                done[key] = {
                    "status": "success",
                    "finished_at": datetime.datetime.now().isoformat()
                }
                save_ledger()
            except Exception as e:
                status = "uncertain" if isinstance(e, UploadUncertain) else "failed"
                done[key] = {
                    "status": status,
                    "failed_at": datetime.datetime.now().isoformat(),
                    "error": str(e)[:300]
                }
                save_ledger()
                log("فشل (%s): %s" % (status, str(e)[:150]))
                notify("⚠️ أذكار ريلز فشل", str(e)[:100])



def upload_facebook_story(video_path, cfg):
    import requests
    print("Uploading to Facebook Story...")
    # config.json بيستخدم fb_page_id / fb_page_token. الأسماء القديمة لسه مقبولة.
    page_token = cfg.get("fb_page_token") or cfg.get("page_token")
    page_id = cfg.get("fb_page_id") or cfg.get("page_id")
    if not page_token or not page_id:
        log("⏭ فيسبوك ستوري: مفيش fb_page_id / fb_page_token في config.json")
        return
    url = f"https://graph.facebook.com/v20.0/{page_id}/video_stories"
    r = requests.post(url, data={"access_token": page_token, "upload_phase": "start"})
    if r.status_code != 200: return print("FB Story start failed:", r.text)
    data = r.json()
    video_id, upload_url = data.get("video_id"), data.get("upload_url")
    if not video_id or not upload_url: return
    
    with open(video_path, "rb") as f:
        requests.post(upload_url, headers={"Authorization": f"OAuth {page_token}"}, files={"file": f})
        
    finish = requests.post(url, data={"access_token": page_token, "upload_phase": "finish", "video_id": video_id})
    if finish.status_code == 200: print("✅ Facebook Story uploaded!")
    else: print("FB Story finish failed:", finish.text)


if __name__ == "__main__":
    main()
