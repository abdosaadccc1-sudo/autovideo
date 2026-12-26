"""النشر المجدول للقرآن: بياخد الآيات اللي عليها الدور، ولو نجح يتقدم للي بعدها."""
try:
    import fcntl
except ImportError:  # ويندوز
    from autovideo.compat import fcntl_shim as fcntl
import os
import subprocess
import sys
import time

from autovideo import config, history, notify
from autovideo.quran import pick, schedule

LOCK_FILE = os.path.join(config.BASE, ".quran_lock")


def main(cfg_path=None, runner=subprocess.run, log=print, env=None, now=None,
         dry_run=False):
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("فيه فيديو قرآن مجدول شغال بالفعل")
        return 0

    # حزام أمان: السلوت ده اتنشر النهاردة؟ مفيش تاني. من غير السطر ده الـWorker
    # وجدولة جيت هاب بينشروا نفس الموعد مرتين. المفتاح بيتحسب هنا مرة واحدة
    # وبيسافر للعملية اللي بتبني الفيديو عشان السجل يتكتب بنفس السلوت.
    slot_key = history.slot_key("quran")
    if not dry_run and history.published_today(slot_key):
        log("already published today, skipped (%s)" % slot_key)
        return 0

    c = schedule.load(cfg_path)
    s = int(c["surah"])
    env = os.environ if env is None else env
    stamp = now or time.localtime()
    weekday = (stamp.tm_wday + 1) % 7
    day = (c.get("days") or {}).get(str(weekday)) or {}
    mins = schedule.slot_minutes(c, weekday, env.get("AV_QSLOT"))
    rec = c["reciter"]

    if not c.get("random") and not str(rec).startswith("mp3q:"):
        raise ValueError("القارئ المحفوظ في الجدولة قديم. اختار قارئ من القائمة واحفظ الجدولة تاني")

    if c.get("random"):
        s, a, b, rec = pick.random_pick(mins or 3)
        ns, na = c["surah"], c["ayah"]
    elif mins:
        a = int(c["ayah"]) if 1 <= int(c["ayah"]) <= schedule.AYAT[s - 1] else 1
        b, _ = pick.range_for(rec, s, a, mins * 60)
        ns, na = (s % 114 + 1, 1) if b == schedule.AYAT[s - 1] else (s, b + 1)
    else:
        a, b, ns, na = schedule.next_position(s, int(c["ayah"]), int(c["count"]))

    log("%s سورة %d من آية %d إلى %d"
        % (time.strftime("%Y-%m-%d %H:%M", stamp), s, a, b))

    cmd = [sys.executable, "-u", "-m", "autovideo.quran.video", str(s), str(a), str(b), rec]
    src = day if any(k in day for k in ("fb", "yt", "tt")) else c
    if dry_run:
        # الفيديو يتعمل والنشر يتقفل: أعلام المنصات بتيجي من ملف الجدولة مش
        # من config.json، فبنشيلها من سطر التشغيل
        log("DRY RUN: publishing off")
        cmd.append("--nosave")
        slot = env.get("AV_QSLOT")
    else:
        cmd += ["--" + k for k in ("fb", "yt", "tt", "ig") if src.get(k)]
        if not src.get("save", True):
            cmd.append("--nosave")
        slot = env.get("AV_QSLOT")
    if slot and not dry_run:
        cmd = ([x for x in cmd if x not in ("--fb", "--yt", "--tt", "--ig", "--nosave")]
               + ["--fb", "--yt", "--tt", "--ig", "--note", "--nosave"])

    # العملية اللي بتبني الفيديو هي اللي بتكتب السجل، فبتاخد مفتاح السلوت
    # من هنا بدل ما تحسبه بعد البناء (البناء ممكن ياخد نص ساعة ويقع في سلوت تاني).
    os.environ["AV_SLOT_KEY"] = slot_key
    rc = runner(cmd, cwd=config.BASE).returncode
    if rc != 0:
        log("فشل (كود %d)، هيعيد نفس الآيات المرة الجاية" % rc)
        return rc

    pick.add_hist(s, a, b, rec)
    now_cfg = schedule.load(cfg_path)
    if (now_cfg["surah"], now_cfg["ayah"]) == (c["surah"], c["ayah"]):
        # لو غيرت البداية من اللوحة أثناء الشغل نحترمها
        now_cfg.update(surah=ns, ayah=na)
        schedule.save(now_cfg, cfg_path)
    log("الدور الجاي: سورة %d آية %d" % (ns, na))
    return 0


def cli():
    dry = "--dry-run" in sys.argv[1:]
    try:
        return main(dry_run=dry)
    except Exception as e:
        print("فشل فيديو القرآن المجدول:", str(e)[:200], flush=True)
        try:
            notify.notify("AutoVideo", "❌ فشل فيديو القرآن المجدول: " + str(e)[:150],
                          level="error")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(cli())
