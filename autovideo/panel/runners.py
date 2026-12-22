"""مشغّل جدولة الأذكار اليدوي اللي زر اللوحة بيشغّله ويوقفه.

بيشتغل في خيط جوه اللوحة، وكل دقيقة بينادي منفّذ الأذكار. الإيقاف بيستنى
النداء الجاري يخلص، مش بيقتل الفيديو اللي بيتعمل.
"""
import os
import subprocess
import sys
import threading
import time

from autovideo import config

LOG = os.path.join(config.BASE, "adhkar_scheduler.log")
INTERVAL = 60

LOCK = threading.Lock()
STOP = threading.Event()
STATE = {"thread": None, "enabled": False, "last_check": None,
         "last_exit": None, "last_error": None}


def status():
    with LOCK:
        th = STATE["thread"]
        return {"enabled": bool(STATE["enabled"]),
                "alive": bool(th is not None and th.is_alive()),
                "last_check": STATE["last_check"],
                "last_exit": STATE["last_exit"],
                "last_error": STATE["last_error"]}


def worker(runner=subprocess.run, interval=INTERVAL, log_path=None):
    log_path = log_path or LOG
    try:
        while True:
            with LOCK:
                if not STATE["enabled"]:
                    break
                STATE["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")
            try:
                with open(log_path, "a", encoding="utf-8") as logf:
                    logf.write("\n--- SCHEDULER CHECK %s ---\n" % STATE["last_check"])
                    logf.flush()
                    result = runner([sys.executable, "-u", "-m", "autovideo.adhkar.auto"],
                                    cwd=config.BASE, stdout=logf,
                                    stderr=subprocess.STDOUT, check=False)
                with LOCK:
                    STATE["last_exit"] = result.returncode
                    STATE["last_error"] = None
            except Exception as e:
                with LOCK:
                    STATE["last_exit"] = None
                    STATE["last_error"] = str(e)[:250]
                try:
                    with open(log_path, "a", encoding="utf-8") as f:
                        f.write("\nSCHEDULER ERROR: %s\n" % str(e)[:500])
                except Exception:
                    pass
            if STOP.wait(interval):
                break
    finally:
        with LOCK:
            STATE["enabled"] = False
            STATE["thread"] = None


def start(runner=subprocess.run, interval=INTERVAL, log_path=None):
    """(نجح, رسالة) — نفس شكل الرد اللي اللوحة بتبعته."""
    with LOCK:
        th = STATE["thread"]
        if th is not None and th.is_alive():
            if STATE["enabled"]:
                return True, "الجدولة تعمل بالفعل"
            return False, "المشغّل ينهي عملية حالية؛ انتظر قليلًا ثم حاول"
        STOP.clear()
        STATE["enabled"] = True
        th = threading.Thread(target=worker, kwargs={"runner": runner, "interval": interval,
                                                    "log_path": log_path},
                              name="adhkar-scheduler", daemon=True)
        STATE["thread"] = th
        th.start()
    return True, "تم تشغيل الجدولة اليدوية"


def stop():
    with LOCK:
        STATE["enabled"] = False
        STOP.set()
    return status()
