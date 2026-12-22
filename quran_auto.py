"""النشر المجدول للقرآن: بياخد الآيات اللي عليها الدور، ولو نجح يتقدم للي بعدها."""
import fcntl, json, os, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "quran_schedule.json")
AYAT = [int(x) for x in """7 286 200 176 120 165 206 75 129 109 123 111 43 52 99 128 111 110 98 135 112 78 118 64
77 227 93 88 69 60 34 30 73 54 45 83 182 88 75 85 54 53 89 59 37 35 38 29 18 45 60 49 62 55 78 96 29 22 24 13 14 11 11 18
12 12 30 52 52 44 28 28 20 56 40 31 50 40 46 42 29 19 36 25 22 17 19 26 30 20 15 21 11 8 8 19 5 8 8 11 11 8 3 9 5 4 7 3 6
3 5 4 5 6""".split()]


def next_position(surah, ayah, count):
    """(من، إلى، السورة الجاية، الآية الجاية)"""
    total = AYAT[surah - 1]
    ayah = ayah if 1 <= ayah <= total else 1
    end = min(total, ayah + count - 1)
    if end == total:
        return ayah, end, surah % 114 + 1, 1
    return ayah, end, surah, end + 1


def load():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)


def main():

    lock = open(os.path.join(BASE, ".quran_lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("فيه فيديو قرآن مجدول شغال بالفعل")
        return 0
    c = load()
    s = int(c["surah"])
    import quran_pick
    day = (c.get("days") or {}).get(str((time.localtime().tm_wday + 1) % 7)) or {}
    mins = float(day.get("mins") or c.get("mins") or 0)
    rec = c["reciter"]
    slot = os.environ.get("AV_QSLOT")
    if slot:
        mins = 2.0
    if not c.get("random") and not str(rec).startswith("mp3q:"):
        raise ValueError("القارئ المحفوظ في الجدولة قديم. اختار قارئ من القائمة واحفظ الجدولة تاني")
    if c.get("random"):
        s, a, b, rec = quran_pick.random_pick(mins or 3)
        ns, na = c["surah"], c["ayah"]
    elif mins:
        a = int(c["ayah"]) if 1 <= int(c["ayah"]) <= AYAT[s - 1] else 1
        b, _ = quran_pick.range_for(rec, s, a, mins * 60)
        ns, na = (s % 114 + 1, 1) if b == AYAT[s - 1] else (s, b + 1)
    else:
        a, b, ns, na = next_position(s, int(c["ayah"]), int(c["count"]))
    print(time.strftime("%Y-%m-%d %H:%M"), "سورة %d من آية %d إلى %d" % (s, a, b), flush=True)
    cmd = [sys.executable, "-u", os.path.join(BASE, "quran_video.py"), str(s), str(a), str(b), rec]
    src = day if any(k in day for k in ("fb", "yt", "tt")) else c
    cmd += ["--" + k for k in ("fb", "yt", "tt", "ig") if src.get(k)]
    if not src.get("save", True):
        cmd.append("--nosave")
    if slot:
        cmd = [x for x in cmd if x not in ("--fb", "--yt", "--tt", "--ig", "--nosave")] + ["--fb", "--yt", "--tt", "--ig", "--note", "--nosave"]
    rc = subprocess.run(cmd, cwd=BASE).returncode
    if rc != 0:
        print("فشل (كود %d)، هيعيد نفس الآيات المرة الجاية" % rc)
        return rc
    quran_pick.add_hist(s, a, b, rec)
    now = load()
    if (now["surah"], now["ayah"]) == (c["surah"], c["ayah"]):   # لو غيرت البداية من اللوحة أثناء الشغل نحترمها
        now.update(surah=ns, ayah=na)
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(now, f, ensure_ascii=False)
    print("الدور الجاي: سورة %d آية %d" % (ns, na))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("فشل فيديو القرآن المجدول:", str(e)[:200], flush=True)
        try:
            subprocess.run(["termux-notification", "--title", "AutoVideo",
                            "--content", "❌ فشل فيديو القرآن المجدول: " + str(e)[:150]], timeout=15)
        except Exception:
            pass
        sys.exit(1)

# fixquran-v1
