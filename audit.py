import glob, json, os, re, subprocess


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:
        return "ERR %s" % e


def probe(path, stream):
    out = sh('ffprobe -v error -select_streams %s -show_entries stream=duration '
             '-of default=nw=1:nk=1 "%s"' % (stream, path))
    try:
        return float(out.splitlines()[0])
    except Exception:
        return None


def fmt(x):
    return "none" if x is None else "%.2f" % x


# ---------- 1. scenes ----------
mp3s = glob.glob("*/0.mp3")
print("=== 1. SCENES (audio vs clip) ===")
if not mp3s:
    print("no */0.mp3 found, run from ~/autovideo")
    work = None
else:
    work = os.path.dirname(max(mp3s, key=os.path.getmtime))
    print("work dir:", work)
    idx = sorted(int(re.match(r"(\d+)\.mp3$", os.path.basename(p)).group(1))
                 for p in glob.glob(work + "/*.mp3")
                 if re.match(r"\d+\.mp3$", os.path.basename(p)))
    total_a = 0.0
    bad = 0
    for i in idx:
        a = probe("%s/%d.mp3" % (work, i), "a:0")
        total_a += a or 0
        clip = "%s/%d.mp4" % (work, i)
        if not os.path.exists(clip):
            print("scene %2d  audio %6s  clip MISSING" % (i + 1, fmt(a)))
            continue
        v, ca = probe(clip, "v:0"), probe(clip, "a:0")
        ok = (a and v and ca and v >= a - 0.05 and abs(v - ca) < 0.15 and v - a < 0.8)
        if not ok:
            bad += 1
        print("scene %2d  mp3 %6s  clip v %6s a %6s  %s" %
              (i + 1, fmt(a), fmt(v), fmt(ca), "OK" if ok else "<<< PROBLEM"))
    print("scenes with problems:", bad, "| total narration: %.1fs" % total_a)

# ---------- 2. final video ----------
print("\n=== 2. FINAL VIDEO ===")
cands = [p for p in glob.glob("*.mp4") + (glob.glob(work + "/final*.mp4") if work else [])
         if not re.search(r"(_part|_seg|_src)", p)]
if not cands:
    print("no final mp4 found")
for p in sorted(cands, key=os.path.getmtime)[-3:]:
    v, a = probe(p, "v:0"), probe(p, "a:0")
    flag = "OK" if (v and a and abs(v - a) < 0.3) else "<<< audio/video length mismatch"
    print("%s  video %s  audio %s  %s" % (p, fmt(v), fmt(a), flag))

# ---------- 3. upload flags ----------
print("\n=== 3. STATE FLAGS ===")
try:
    st = json.load(open("state.json", encoding="utf-8"))

    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items():
                p = path + "/" + str(k)
                if re.search(r"upload|uncertain|final|published", str(k), re.I) and not isinstance(v, (dict, list)):
                    print(p, "=", v)
                walk(v, p)
        elif isinstance(o, list):
            for n, v in enumerate(o[:50]):
                walk(v, "%s[%d]" % (path, n))
    walk(st)
except Exception as e:
    print("cannot read state.json:", e)

# ---------- 4. scheduling ----------
print("\n=== 4. SCHEDULING ===")
print("crontab:\n" + (sh("crontab -l 2>&1") or "(empty)"))
print("crond running:", sh("pgrep -a crond") or sh("pgrep -a cron") or "NO")
print("wake-lock:", sh("ls $PREFIX/var/run 2>/dev/null | head -3") or "n/a")
print("battery:", sh("termux-battery-status 2>/dev/null | head -8") or "n/a")
logs = sorted(glob.glob("*.log") + glob.glob("logs/*"), key=os.path.getmtime)[-1:]
for l in logs:
    print("last log:", l)
    print(sh('tail -n 8 "%s"' % l))
