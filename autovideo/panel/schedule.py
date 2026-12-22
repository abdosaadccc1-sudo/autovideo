"""جدولة الفيديو: ملف الجدولة، تحديث الكرون، وقراءة الموعد الجاي."""
import json
import os
import subprocess
import time

from autovideo import config

SCHED_FILE = os.path.join(config.BASE, "schedule.json")
RUNNER = os.path.join(config.BASE, "run_video.sh")

DEFAULT_SCHED = {"days": {"0": {"on": True, "h": 22, "m": 0},
                          "2": {"on": True, "h": 22, "m": 0},
                          "4": {"on": True, "h": 22, "m": 0}}}
DAY_NAMES = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]


def get_sched(path=None):
    try:
        with open(path or SCHED_FILE, encoding="utf-8") as f:
            c = json.load(f)
    except Exception:
        return DEFAULT_SCHED
    return c if isinstance(c, dict) and "days" in c else DEFAULT_SCHED


def normalize(data):
    """يتحقق من جدول جاي من اللوحة. بيرمي ValueError لو فيه قيمة غلط."""
    days = {}
    for d in range(7):
        e = (data.get("days") or {}).get(str(d)) or {}
        h, m = int(e.get("h", 0)), int(e.get("m", 0))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError("ساعة أو دقيقة غير صحيحة")
        days[str(d)] = {"on": bool(e.get("on")), "h": h, "m": m,
                        "mins": max(0.0, min(60.0, float(e.get("mins") or 0))),
                        "yt": bool(e.get("yt", True)), "fb": bool(e.get("fb")),
                        "tt": bool(e.get("tt"))}
    return {"days": days}


def save_sched(cfg, path=None):
    with open(path or SCHED_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def apply_cron(cfg, runner=subprocess.run, base=None):
    """يكتب سطور الكرون بتاعة المواعيد المفعّلة، ويسيب أي سطر تاني زي ما هو."""
    base = base or config.BASE
    out = runner(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout or ""
    keep = [l for l in out.splitlines()
            if l.strip() and "run_video.sh" not in l and "run.sh" not in l]
    for d in range(7):
        e = cfg["days"][str(d)]
        if e["on"]:
            keep.append("%d %d * * %d AV_SCHED=1 %s/run_video.sh" % (e["m"], e["h"], d, base))
    runner(["crontab", "-"], input="\n".join(keep) + "\n", text=True, timeout=10, check=True)
    return keep


def set_sched(data, runner=subprocess.run, path=None, base=None):
    """يحفظ الجدولة ويحدّث الكرون. بيرمي ValueError لو القيم غلط."""
    cfg = normalize(data)
    save_sched(cfg, path)
    apply_cron(cfg, runner, base)
    return cfg


def next_run(cfg, now=None):
    """(وقت التنفيذ الجاي كـ timestamp, اليوم, الساعة, الدقيقة) أو None."""
    now = time.time() if now is None else now
    best = None
    for d in range(7):
        e = (cfg.get("days") or {}).get(str(d)) or {}
        if not e.get("on"):
            continue
        h, m = int(e.get("h", 0)), int(e.get("m", 0))
        for k in range(0, 9):
            t = time.localtime(now + k * 86400)
            ts = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
            if ts > now and (t.tm_wday + 1) % 7 == d:
                if best is None or ts < best[0]:
                    best = (ts, d, h, m)
                break
    return best


def describe(cfg, now=None, runner=subprocess.run):
    """نفس الشكل اللي اللوحة بتبعته لزر الجدولة."""
    res = {"cron": "", "crond": False, "next": "", "in_secs": None, "label": ""}
    try:
        res["crond"] = runner(["pgrep", "-x", "crond"],
                              capture_output=True, timeout=5).returncode == 0
    except Exception:
        pass
    now = time.time() if now is None else now
    best = next_run(cfg, now)
    try:
        tab = runner(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout or ""
    except Exception:
        tab = ""
    days = [DAY_NAMES[d] for d in range(7)
            if ((cfg.get("days") or {}).get(str(d)) or {}).get("on")]
    if best and any("run_video.sh" in l and not l.lstrip().startswith("#")
                    for l in tab.splitlines()):
        res["cron"] = "1"
        res["in_secs"] = int(best[0] - now)
        res["days"] = days
        res["next"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(best[0]))
        res["label"] = "%s %d:%02d %s" % (DAY_NAMES[best[1]], (best[2] % 12) or 12, best[3],
                                          "ص" if best[2] < 12 else "م")
    return res
