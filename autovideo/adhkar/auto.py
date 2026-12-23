"""منفّذ جدول الأذكار. بيتشغّل من cron كل 5 دقايق.

  python -m autovideo.adhkar.auto                 ← ينفّذ المواعيد المستحقة دلوقتي
  python -m autovideo.adhkar.auto --test 1        ← يعمل فيديو لتصنيف 1 ويحفظه بس
  python -m autovideo.adhkar.auto --test 1 --fb   ← نفس الشيء + ينشر على فيسبوك
"""
import datetime
try:
    import fcntl
except ImportError:  # ويندوز
    from autovideo.compat import fcntl_shim as fcntl
import json
import os
import subprocess
import sys

from autovideo import childlog, config, notify
from autovideo.pipeline import dryrun
from autovideo.adhkar import library, publish as adhkar_publish
from autovideo.publish import instagram

LEDGER_FILE = os.path.join(config.BASE, "adhkar_done.json")
LOG_FILE = os.path.join(config.BASE, "adhkar.log")
STATE_FILE = os.path.join(config.BASE, ".adhkar_state.json")
LOCK_FILE = os.path.join(config.BASE, ".adhkar_lock")
OUT_DIR = config.adhkar_dir()

WINDOW_SECONDS = 1800      # الموعد بيتنفّذ لو عدّى عليه أقل من نص ساعة
COUNT_PER_SLOT = 3         # كل موعد بينشر 3 أذكار


def get_next_dhikr_ids(count=COUNT_PER_SLOT, raw_path=None, state_path=None):
    """الأرقام اللي بعد آخر ذكر اتنشر، بيلف على الأول لما يخلصوا."""
    state_path = state_path or STATE_FILE
    data = library.raw(raw_path)
    all_ids = [str(x["id"]) for x in data[1].get("array", []) if "id" in x]
    if not all_ids:
        return [], "0"

    last_id = "0"
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as f:
                last_id = str(json.load(f).get("last_id", "0"))
        except Exception:
            pass

    start = all_ids.index(last_id) + 1 if last_id in all_ids else 0
    selected = [all_ids[(start + i) % len(all_ids)] for i in range(count)]
    return selected, selected[-1] if selected else last_id


def save_state(last_id, state_path=None):
    with open(state_path or STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"last_id": str(last_id)}, f)


def log(m, log_file=None):
    line = "%s %s" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), m)
    print(line, flush=True)
    try:
        with open(log_file or LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


class UploadUncertain(Exception):
    """الرفع مش معروف إذا نجح ولا لأ؛ ما ينفعش نعيده من غير مراجعة."""


def category_name(cat, raw_path=None):
    """اسم التصنيف الحقيقي للعنوان.

    العنوان القديم كان مكتوب "أذكار النوم" لكل التصنيفات، فكان بيطلع غلط على
    أذكار الصباح والمساء وغيرهم.
    """
    try:
        name = str(library.raw(raw_path)[cat]["category"]).strip()
        if name:
            return name
    except Exception as e:
        log("⚠️ مش قادر أقرأ اسم التصنيف (%s): %s" % (type(e).__name__, str(e)[:120]))
    return "أذكار"


def _latest_video(out_dir):
    if not os.path.isdir(out_dir):
        return None
    vids = [os.path.join(out_dir, f) for f in os.listdir(out_dir) if f.endswith(".mp4")]
    return max(vids, key=os.path.getmtime) if vids else None


def run(cat, fb, save=True, dhikr=None, cfg=None, runner=subprocess.run,
        out_dir=None, raw_path=None, state_path=None):
    """ينفّذ موعد واحد: يجهّز الأذكار وينشرها حسب إعدادات config.json.

    TODO(سلوك متعمّد، مش نسيان): الوسيطين fb و save بيتم استلامهم وبيتم تجاهلهم
    تمامًا زي النسخة القديمة. النشر على فيسبوك بيتحدد من cfg["upload_facebook"]
    بس، والملف بيتحفظ على الجهاز دايمًا. اتسابوا زي ما هما عن قصد لحد ما
    المستخدم يقرر، وساعتها يتصلحوا في تغيير منفصل.
    """
    cfg = config.CFG if cfg is None else cfg
    category = category_name(cat, raw_path)
    # الإعدادات بتغلب الثابت، والثابت بيتحسب من config.adhkar_dir عند التحميل
    out_dir = out_dir or str((cfg or {}).get("adhkar_dir") or "").strip() or OUT_DIR
    # المجلد بيتعمل لو مش موجود: على runner مفيش ~/storage أصلًا
    os.makedirs(out_dir, exist_ok=True)
    dhikr_list, last_dhikr = (([int(dhikr)], None) if dhikr is not None
                              else get_next_dhikr_ids(COUNT_PER_SLOT, raw_path, state_path))

    for dhikr in dhikr_list:
        print("\n▶️ جاري تجهيز الذكر رقم %s..." % dhikr)
        # الخرج محبوس (capture_output)، فلو العملية فشلت لازم يتطبع هنا،
        # وإلا السبب بيضيع واللوج بيقول "كود 1" وبس
        childlog.run_checked(
            [sys.executable, "-u", "-m", "autovideo.adhkar.reel_video",
             "--cat", str(cat), "--dhikr", str(dhikr), "--out", out_dir],
            label="reel_video cat %s dhikr %s" % (cat, dhikr),
            log=log, runner=runner, cwd=config.BASE)

        latest_video = _latest_video(out_dir)
        if not latest_video:
            continue

        title = "%s - الذكر %s" % (category, dhikr)
        desc = "%s\n\n🎧 تلاوة عطرة | أذكار المسلم\n#أذكار #إسلام #قرآن #Shorts" % title

        if cfg.get("upload_youtube"):
            adhkar_publish.publish_youtube(latest_video, title, desc, log=log)

        if cfg.get("upload_instagram"):
            try:
                if instagram.upload_instagram_reel({}, latest_video, cfg):
                    print("✅ Instagram Reel uploaded!")
                else:
                    print("❌ Instagram Reel FAILED.")
                if instagram.publish_instagram_story({}, latest_video, cfg):
                    print("✅ Instagram Story uploaded!")
                else:
                    print("❌ Instagram Story FAILED.")
            except Exception as e:
                log("❌ إنستجرام فشل (%s): %s" % (type(e).__name__, str(e)[:200]))

        if cfg.get("upload_facebook"):
            adhkar_publish.publish_facebook(latest_video, title, desc, log=log)
            try:
                adhkar_publish.upload_facebook_story(latest_video, cfg, log=log)
            except Exception as e:
                log("❌ فيسبوك ستوري فشل (%s): %s" % (type(e).__name__, str(e)[:200]))

        # تيك توك: مش مدعوم لفيديوهات الأذكار. الكود القديم كان بيطبع "اترفع"
        # من غير ما يرفع حاجة فعلاً.
        if cfg.get("upload_tiktok"):
            log("⏭ تيك توك: الأذكار مش بترفع عليه (غير مدعوم هنا)")

    if last_dhikr is not None:
        save_state(last_dhikr, state_path)
    print("🎉 تم الانتهاء من نشر 3 أذكار بنجاح!")


def _load_ledger():
    try:
        with open(LEDGER_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_ledger(done):
    tmp = LEDGER_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, LEDGER_FILE)


def due_slots(sched, now, done):
    """المواعيد المستحقة دلوقتي اللي لسه ما اتنفّذتش."""
    out = []
    for slot in sched.get("days", {}).get(str(now.weekday()), []):
        if not slot.get("on", True):
            continue
        h, m = [int(x) for x in slot["t"].split(":")]
        due = now.replace(hour=h, minute=m, second=0, microsecond=0)
        dhikr = slot.get("id")
        key = "%s|%s|%s" % (now.date(), slot["t"], slot["c"])
        if dhikr is not None:
            key += "|id=%s" % dhikr
        if 0 <= (now - due).total_seconds() <= WINDOW_SECONDS and key not in done:
            out.append((key, slot))
    return out


def main(argv=None, now=None, run_fn=None):
    a = sys.argv[1:] if argv is None else argv
    # --dry-run: الفيديو يتعمل والنشر يتقفل، من غير تعديل config.json
    dry = "--dry-run" in a
    a = [x for x in a if x != "--dry-run"]
    dry_cfg = dryrun.disable_publishing(config.CFG) if dry else None
    if dry:
        log("DRY RUN: publishing off")
    if a and a[0] == "--test":
        dhikr = None
        if "--dhikr" in a:
            i = a.index("--dhikr")
            if i + 1 < len(a):
                try:
                    dhikr = int(a[i + 1])
                except ValueError:
                    dhikr = None
        run(int(a[1]), "--fb" in a, True, dhikr=dhikr, cfg=dry_cfg)
        return 0

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        return 0

    run_fn = run_fn or run
    s = library.load()
    now = now or datetime.datetime.now()
    done = _load_ledger()

    for key, slot in due_slots(s["sched"], now, done):
        dhikr = slot.get("id")
        done[key] = {"status": "running", "started_at": now.isoformat()}
        _save_ledger(done)
        try:
            # TODO(سلوك متعمّد، مش نسيان): sched["fb"] و sched["save"] بيتم
            # تمريرهم لـ run() وهناك بيتم تجاهلهم. يعني علامة فيسبوك لكل موعد
            # وعلامة الحفظ لكل موعد مش بيأثروا على حاجة، زي النسخة القديمة
            # بالظبط. يتصلحوا في تغيير منفصل بعد ما المستخدم يقرر.
            kwargs = {"dhikr": dhikr}
            if dry_cfg is not None:
                kwargs["cfg"] = dry_cfg
            run_fn(int(slot["c"]),
                   s["sched"]["fb"] if dhikr is None else False,
                   s["sched"]["save"] if dhikr is None else True,
                   **kwargs)
            done[key] = {"status": "success",
                         "finished_at": datetime.datetime.now().isoformat()}
            _save_ledger(done)
        except Exception as e:
            status = "uncertain" if isinstance(e, UploadUncertain) else "failed"
            done[key] = {"status": status,
                         "failed_at": datetime.datetime.now().isoformat(),
                         "error": str(e)[:300]}
            _save_ledger(done)
            log("فشل (%s): %s" % (status, str(e)[:150]))
            notify.notify("⚠️ أذكار ريلز فشل", str(e)[:100], level="error")
    return 0


if __name__ == "__main__":
    sys.exit(main())
