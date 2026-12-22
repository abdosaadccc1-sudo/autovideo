#!/usr/bin/env python3
import http.server
import socketserver
import json
import os
import signal
import subprocess
import sys
import time
import threading
import urllib.request
import urllib.error
from urllib.parse import parse_qs
import adhkar_bg
import quote_lib  # QB_V2
import smart_sched  # SMART_V1
import stats_lib  # STATS_V1

PORT = 8767
BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "state.json")
CUSTOM_FILE = os.path.join(BASE, "custom_settings.json")
LOG_FILE = os.path.join(BASE, "panel.log")
QLOG = os.path.join(BASE, "quran.log")
QPROC = {"p": None}
ADKLOG = os.path.join(BASE, "adhkar_reel.log")
QUOTE_LOG = os.path.join(BASE, "quote.log")
QUOTEPROC = {"p": None}
ADKPROC = {"p": None, "cat": None, "dhikr": None, "platforms": [], "started": 0}
QREC = ["Abdul_Basit_Murattal_192kbps", "Abdul_Basit_Mujawwad_128kbps", "Husary_128kbps",
"Minshawy_Murattal_128kbps", "Maher_AlMuaiqly_64kbps", "Alafasy_128kbps"]

process = None
START_LOCK = threading.Lock()
try:
    import adhkar_api
except Exception:
    adhkar_api = None
QSCHED_FILE = os.path.join(BASE, "quran_schedule.json")
QUOTE_SCHED_FILE = os.path.join(BASE, "quote_schedule.json")

SW_JS = """
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
"""


def to_int(v, default):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def to_float(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def kill_process():
    global process
    if process and process.poll() is None:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass



import shutil
HIST_FILE = os.path.join(BASE, "history.json")
EXP_FILE = os.path.join(BASE, "key_expiry.json")
LOCK_FILE = os.path.join(BASE, ".lock")

_net = {"t": 0, "mbps": None, "busy": False, "want": 0}


# Adhkar scheduler: manual start/stop only; never starts with the panel.
ADK_SCHED_LOG = os.path.join(BASE, "adhkar_scheduler.log")
ADK_SCHED_LOCK = threading.RLock()
ADK_SCHED_STOP = threading.Event()
ADK_SCHED = {
    "enabled": False, "thread": None, "last_check": None,
    "last_exit": None, "last_error": None
}

PLAT_KEYS = ["upload_youtube", "upload_instagram", "upload_facebook", "upload_tiktok"]
def adhkar_platforms(new=None):
    p = os.path.join(BASE, "config.json")
    c = json.load(open(p, encoding="utf-8"))
    if new:
        for k in PLAT_KEYS:
            if k in new:
                c[k] = bool(new[k])
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    return {k: bool(c.get(k)) for k in PLAT_KEYS}

def adhkar_scheduler_status():
    with ADK_SCHED_LOCK:
        th = ADK_SCHED.get("thread")
        return {
            "enabled": bool(ADK_SCHED.get("enabled")),
            "worker_running": bool(th and th.is_alive()),
            "last_check": ADK_SCHED.get("last_check"),
            "last_exit": ADK_SCHED.get("last_exit"),
            "last_error": ADK_SCHED.get("last_error")
        }

def adhkar_scheduler_worker():
    try:
        while not ADK_SCHED_STOP.is_set():
            with ADK_SCHED_LOCK:
                if not ADK_SCHED["enabled"]:
                    break
                ADK_SCHED["last_check"] = time.strftime("%Y-%m-%d %H:%M:%S")

            try:
                with open(ADK_SCHED_LOG, "a", encoding="utf-8") as logf:
                    logf.write(
                        "\n--- SCHEDULER CHECK %s ---\n" %
                        ADK_SCHED["last_check"]
                    )
                    logf.flush()
                    result = subprocess.run(
                        [sys.executable, "-u",
                         os.path.join(BASE, "adhkar_auto.py")],
                        cwd=BASE, stdout=logf, stderr=subprocess.STDOUT,
                        check=False
                    )
                with ADK_SCHED_LOCK:
                    ADK_SCHED["last_exit"] = result.returncode
                    ADK_SCHED["last_error"] = None
            except Exception as e:
                with ADK_SCHED_LOCK:
                    ADK_SCHED["last_exit"] = None
                    ADK_SCHED["last_error"] = str(e)[:250]
                try:
                    with open(ADK_SCHED_LOG, "a", encoding="utf-8") as f:
                        f.write("\nSCHEDULER ERROR: %s\n" % str(e)[:500])
                except Exception:
                    pass

            # Check once per minute. Stop takes effect after the current
            # adhkar_auto invocation finishes; it does not kill its video.
            if ADK_SCHED_STOP.wait(60):
                break
    finally:
        with ADK_SCHED_LOCK:
            ADK_SCHED["enabled"] = False
            ADK_SCHED["thread"] = None

def adhkar_scheduler_start():
    with ADK_SCHED_LOCK:
        th = ADK_SCHED.get("thread")
        if th is not None and th.is_alive():
            if ADK_SCHED["enabled"]:
                return True, "الجدولة تعمل بالفعل"
            return False, "المشغّل ينهي عملية حالية؛ انتظر قليلًا ثم حاول"
        ADK_SCHED_STOP.clear()
        ADK_SCHED["enabled"] = True
        th = threading.Thread(
            target=adhkar_scheduler_worker,
            name="adhkar-scheduler", daemon=True
        )
        ADK_SCHED["thread"] = th
        th.start()
    return True, "تم تشغيل الجدولة اليدوية"

def adhkar_scheduler_stop():
    with ADK_SCHED_LOCK:
        ADK_SCHED["enabled"] = False
        ADK_SCHED_STOP.set()
    return adhkar_scheduler_status()


def _net_measure():
    import urllib.request
    try:
        t = time.time()
        req = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=500000",
                                     headers={"User-Agent": "Mozilla/5.0"})
        d = urllib.request.urlopen(req, timeout=6).read()
        dt = max(time.time() - t, 0.01)
        _net["mbps"] = round(len(d) * 8 / dt / 1e6, 1)
    except Exception:
        _net["mbps"] = None
    _net["t"] = time.time()
    _net["busy"] = False


def _net_speed():
    """يرجّع آخر قياس فوراً، والقياس الجديد يتم في الخلفية (مش بيعطّل الطلبات)."""
    if time.time() - _net["t"] > 8 and not _net["busy"]:
        _net["busy"] = True
        threading.Thread(target=_net_measure, daemon=True).start()
    return _net["mbps"]


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def lock_pid():
    """لو فيه auto_video شغال (من اللوحة أو من الكرون) يرجّع رقم عمليته."""
    try:
        import fcntl
        f = open(LOCK_FILE, "a+")
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
            return None
        except OSError:
            f.seek(0)
            try:
                return int((f.read() or "0").strip() or 0) or -1
            except ValueError:
                return -1
        finally:
            f.close()
    except Exception:
        return None


def is_running():
    if process is not None and process.poll() is None:
        return True
    return lock_pid() is not None or quran_running()


def quran_running():
    """فيديو قرآن شغال (من اللوحة أو من الجدولة)."""
    p = (globals().get("QPROC") or {}).get("p")
    if p is not None and p.poll() is None:
        return True
    try:
        return subprocess.run(["pgrep", "-f", "[q]uran_(video|auto)[.]py"], capture_output=True, timeout=3).returncode == 0
    except Exception:
        return False


def main_running():
    if process is not None and process.poll() is None:
        return True
    return lock_pid() is not None


def scheduled_main_running():
    """يكشف تشغيل auto_video.py أو auto_video_candidate.py خارج عملية اللوحة، مثل الجدولة."""
    try:
        r = subprocess.run(
            ["pgrep", "-f", "[a]uto_video(_candidate)?[.]py"],
            capture_output=True, timeout=3
        )
        return r.returncode == 0
    except FileNotFoundError:
        # Windows: pgrep مش موجود، ومفيش جدولة خارجية على الويندوز.
        return False
    except Exception:
        # عند تعذر الفحص نمنع البدء احتياطياً.
        return True


def kill_quran():
    p = (globals().get("QPROC") or {}).get("p")
    try:
        if p is not None and p.poll() is None:
            p.kill()
    except Exception:
        pass
    for pat in ("[q]uran_auto[.]py", "[q]uran_video[.]py"):
        try:
            r = subprocess.run(["pgrep", "-f", pat], capture_output=True, text=True, timeout=5)
            for pid in r.stdout.split():
                subprocess.run(["pkill", "-P", pid, "ffmpeg"], timeout=5)
            subprocess.run(["pkill", "-f", pat], timeout=5)
        except Exception:
            pass


def quran_stages_if_only():
    """شاشة التقدم لفيديو القرآن لما مفيش فيديو عادي شغال."""
    if main_running() or not quran_running():
        return None
    import re as _re
    import stages as _st
    txt = _st.read_tail(globals().get("QLOG") or "", 60000)
    done_n = len(_re.findall(r"(?m)^ayah \d+ done", txt))
    out_seen = "OUT:" in txt
    pid, cmd = None, ""
    try:
        r = subprocess.run(["pgrep", "-af", "[q]uran_video[.]py"], capture_output=True, text=True, timeout=3)
        for ln in r.stdout.splitlines():
            if _re.search(r"quran_video\.py\s+\d+\s+\d+\s+\d+", ln):
                pid = int(ln.split(None, 1)[0]); cmd = ln
                break
    except Exception:
        pass
    total = 0
    m = _re.search(r"quran_video\.py\s+(\d+)\s+(\d+)\s+(\d+)", cmd)
    if m:
        total = max(1, int(m.group(3)) - int(m.group(2)) + 1)
    sel = {"yt": "--yt" in cmd, "fb": "--fb" in cmd, "tt": "--tt" in cmd}
    flags = {}
    for key, tag in (("fb", "FB"), ("yt", "YT")):
        mm = _re.search(r"(?m)^%s: (\d+)" % tag, txt)
        flags[key] = bool(mm and mm.group(1).startswith("2"))
    mm = _re.search(r"(?m)^TT: (\d+)", txt)
    flags["tt"] = bool(mm and mm.group(1) == "0")
    n_up = len(_re.findall(r"(?m)^(FB|YT|TT)(:| failed)", txt))
    if out_seen:
        pc = min(98, 85 + 4 * n_up)
    elif total and done_n >= total:
        pc = 80
    elif total:
        pc = 5 + int(70 * done_n / total)
    else:
        pc = 5
    if out_seen:
        cur = "رفع الفيديو ونشره" if n_up else "تم إنتاج الفيديو، جاري الحفظ والرفع"
    elif total and done_n >= total:
        cur = "دمج الآيات وتجهيز الفيديو النهائي"
    else:
        cur = "معالجة الآيات: %d من %s" % (done_n, total or "؟")
    s1 = "done" if (out_seen or (total and done_n >= total)) else "running"
    s2 = "done" if out_seen else ("running" if s1 == "done" else "waiting")
    s3 = "running" if out_seen else "waiting"
    stg = [{"name": "معالجة الآيات (%d/%s)" % (done_n, total or "؟"), "state": s1, "secs": None},
           {"name": "تجهيز الفيديو النهائي", "state": s2, "secs": None},
           {"name": "الحفظ والرفع", "state": s3, "secs": None}]
    prob = ""
    for ln in reversed(txt.split(chr(10))[-40:]):
        c = _st.classify(ln)
        if c and c[2] != "info":
            prob = c[0] + " — " + c[1]
            break
    t0 = (globals().get("QPROC") or {}).get("t0")
    el = int(time.time() - t0) if t0 else None
    if el is None and pid:
        try:
            e2 = int(time.time() - os.stat("/proc/%d" % pid).st_ctime)
            el = e2 if 0 <= e2 < 86400 else None
        except Exception:
            el = None
    d = {"stages": stg, "percent": pc, "current": cur, "problem": prob, "alive": True,
         "scene": done_n, "scenes_total": total, "title": "🕌 فيديو القرآن",
         "selected": sel, "done_flags": flags, "rc": None,
         "external": not bool(t0), "mbps": _net_speed()}
    if el is not None:
        d["elapsed"] = el
        if pc >= 8:
            d["eta"] = int(el * (100 - pc) / pc)
    try:
        d["free_gb"] = round(shutil.disk_usage(BASE).free / 1e9, 1)
    except Exception:
        d["free_gb"] = None
    return d


def kill_any():
    kill_process()
    pid = lock_pid()
    if pid and pid > 0:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except Exception:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass


def reset_state():
    """يمسح الفيديو الحالي بس يحافظ على قائمة المواضيع المستخدمة (عشان ما تتكررش)."""
    old = read_json(STATE_FILE, {}) or {}
    keep = {"used_topics": old.get("used_topics", []), "job": None}
    if old.get("last_fmt"):
        keep["last_fmt"] = old["last_fmt"]
    try:
        write_json(STATE_FILE, keep)
    except Exception:
        pass


def rotate_log():
    try:
        if os.path.getsize(LOG_FILE) > 3000000:
            with open(LOG_FILE, "rb") as f:
                f.seek(-300000, 2)
                tail = f.read()
            with open(LOG_FILE, "wb") as f:
                f.write(tail)
    except Exception:
        pass


def start_job(cfg):
    global process
    write_json(CUSTOM_FILE, cfg)
    reset_state()
    rotate_log()
    log = open(LOG_FILE, "a", encoding="utf-8")
    log.write(f"\n--- NEW JOB {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    log.flush()
    process = subprocess.Popen(
        [sys.executable, "auto_video_candidate.py"],
        stdout=log, stderr=subprocess.STDOUT,
        cwd=BASE, start_new_session=True,
    )


_cache = {}


def cached(key, ttl, fn):
    now = time.time()
    c = _cache.get(key)
    if c and now - c[0] < ttl:
        return c[1]
    v = fn()
    _cache[key] = (now, v)
    return v


def build_stages():
    _q = quran_stages_if_only()
    if _q is not None:
        return _q
    import stages
    rc = None if process is None else process.poll()
    alive = is_running()
    d = stages.get_stages(LOG_FILE, CUSTOM_FILE, alive, rc)
    try:
        chunk = stages.last_chunk(stages.read_tail(LOG_FILE))
        t0 = None
        for ln in chunk.split(chr(10)):
            t0 = stages._ts(ln)
            if t0:
                break
        pc = d.get("percent", 0) or 0
        if t0 and alive:
            el = int(time.time() - t0)
            d["elapsed"] = el
            if pc >= 3:
                d["eta"] = int(el * (100 - pc) / pc)
    except Exception:
        pass
    st = read_json(STATE_FILE, {}) or {}
    job = st.get("job") or {}
    cfg = read_json(CUSTOM_FILE, {}) or {}
    d["title"] = job.get("title", "")
    d["selected"] = {"yt": bool(cfg.get("upload_yt", True)),
                     "fb": bool(cfg.get("upload_facebook", False)),
                     "tt": bool(cfg.get("upload_tiktok", False)),
                      "ig": bool(cfg.get("upload_instagram", False))}
    d["done_flags"] = {"yt": bool(job.get("video_id")), "fb": bool(job.get("fb_video_id")),
                       "tt": bool(job.get("tiktok_done")),
                        "ig": bool(job.get("ig_media_id"))}
    # Instagram progress is explicit because generic stages may not know this platform.
    if d.get("selected", {}).get("ig"):
        ig_done = bool(job.get("ig_media_id"))
        ig_state = "done" if ig_done else ("running" if alive and job.get("final") else "waiting")
        d.setdefault("stages", []).append({"name": "Instagram Reels", "state": ig_state, "secs": None})
    d["rc"] = None if rc is not None and rc < 0 else rc
    try:
        d["free_gb"] = round(shutil.disk_usage(BASE).free / 1e9, 1)
    except Exception:
        d["free_gb"] = None
    d["mbps"] = _net_speed()
    d["external"] = bool(alive and (process is None or process.poll() is not None))

    # حالة الأذكار مستقلة عن تقدم فيديوهات AutoVideo
    try:
        ap = ADKPROC.get("p")
        arc = ap.poll() if ap is not None else None
        arunning = ap is not None and arc is None
        astart = float(ADKPROC.get("started") or 0)
        d["adhkar"] = {
            "running": arunning,
            "result": "running" if arunning else (
                "done" if arc == 0 else (
                    "error" if arc is not None else "idle"
                )
            ),
            "elapsed": int(max(0, time.time() - astart)) if astart else 0,
            "exit_code": arc,
            "cat": ADKPROC.get("cat"),
            "dhikr": ADKPROC.get("dhikr")
        }
    except Exception as e:
        d["adhkar"] = {"running": False, "result": "unknown", "error": str(e)[:100]}
    return d


def build_problems():
    import stages
    txt = (
        stages.read_tail(LOG_FILE, 300000)
        + chr(10)
        + stages.read_tail(globals().get("QLOG") or "", 100000)
        + chr(10)
        + stages.read_tail(globals().get("ADKLOG") or "", 100000)
    )
    return {"items": stages.scan_problems(txt, 40), "time": time.strftime("%H:%M:%S")}


def build_keys():
    try:
        import keys_check
        r = keys_check.get_keys()
    except Exception as e:
        r = {"items": [], "checking": False, "error": str(e)[:80]}
    if "items" not in r: r["items"] = []
    exp = read_json(EXP_FILE, {}) or {}
    today = time.time()
    for it in r.get("items", []) or []:
        manual_expiry = exp.get(it.get("name", ""))
        if manual_expiry:
            e = manual_expiry
            it["expiry_label"] = "تاريخ الانتهاء اليدوي"
        else:
            e = it.get("expires") or it.get("renew") or ""
            it.setdefault("expiry_label", "ينتهي")
        it["expires"] = e
        it["days_left"] = None
        try:
            t = time.mktime(time.strptime(str(e)[:10], "%Y-%m-%d"))
            it["days_left"] = int((t - today) // 86400) + 1
        except Exception:
            pass
    return r


SCHED_FILE = os.path.join(BASE, "schedule.json")
DEFAULT_SCHED = {"days": {"0": {"on": True, "h": 22, "m": 0}, "2": {"on": True, "h": 22, "m": 0}, "4": {"on": True, "h": 22, "m": 0}}}
DAY_NAMES = ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]

def get_sched():
    c = read_json(SCHED_FILE, None)
    return c if isinstance(c, dict) and "days" in c else DEFAULT_SCHED

def apply_cron(cfg):
    import subprocess as sp
    out = sp.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
    keep = [l for l in out.splitlines() if l.strip() and "run_video.sh" not in l and "run.sh" not in l]
    for d in range(7):
        e = cfg["days"][str(d)]
        if e["on"]:
            keep.append("%d %d * * %d AV_SCHED=1 %s/run_video.sh" % (e["m"], e["h"], d, BASE))
    sp.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True, timeout=10, check=True)

def collect_events(limit=20):
    """يجمع أحداث (نجاح/فشل/توقف) من سجلات الفيديو + events.jsonl بتاع جدولة القرآن."""
    import re
    ev = []
    ts_re = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (RESULT: .*)$")
    for name in ("panel.log", "log.txt"):
        p = os.path.join(BASE, name)
        try:
            with open(p, "rb") as f:
                f.seek(max(0, os.path.getsize(p) - 400000))
                raw = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        for ln in raw.splitlines():
            m = ts_re.match(ln.strip())
            if not m:
                continue
            t, txt = m.group(1), m.group(2)
            if "SUCCESS" in txt:
                ev.append((t, "✅ تم إنشاء الفيديو ورفعه", txt[:160]))
            elif "STOPPED" in txt:
                ev.append((t, "⏸ توقف الفيديو مؤقتاً (الحصة خلصت)", "التقدم محفوظ وهيكمل في المحاولة الجاية. " + txt[:120]))
            elif "FAILED" in txt:
                ev.append((t, "❌ فشل إنشاء الفيديو", txt[:160]))
    try:
        for ln in open(os.path.join(BASE, "events.jsonl"), encoding="utf-8", errors="ignore").read().splitlines()[-100:]:
            try:
                e = json.loads(ln)
                ev.append((e["ts"], e["text"], ""))
            except Exception:
                pass
    except OSError:
        pass
    seen, out = set(), []
    for t, title, body in sorted(ev, reverse=True):
        key = (t, title)
        if key not in seen:
            seen.add(key)
            out.append((t, title, body))
    return out[:limit]

def events_html():
    import html
    rows = "".join('<div class="ev"><b>%s</b><br><small>%s</small><br>%s</div>' % (
        html.escape(title), html.escape(t), html.escape(body)) for t, title, body in collect_events())
    return ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>إشعارات AutoVideo</title></head>'
            '<body style="font-family:sans-serif;padding:12px"><h3>إشعارات AutoVideo</h3>'
            + (rows or "<p>لا توجد أحداث بعد.</p>") + "</body></html>")

def events_atom():
    import hashlib
    import html
    import time as _t
    def iso(t):
        try:
            return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_t.mktime(_t.strptime(t, "%Y-%m-%d %H:%M:%S"))))
        except Exception:
            return _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
    evs = collect_events()
    items = "".join(
        "<entry><title>%s</title><id>urn:autovideo:%s:%s</id><updated>%s</updated>"
        "<link href=\"http://127.0.0.1:%d/\"/><content type=\"text\">%s</content></entry>" % (
            html.escape(title), t.replace(" ", "T"), hashlib.md5(title.encode("utf-8")).hexdigest()[:8],
            iso(t), PORT, html.escape(body or title))
        for t, title, body in evs)
    return ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>AutoVideo</title>'
            '<id>urn:autovideo:feed</id><updated>%s</updated>%s</feed>' % (iso(evs[0][0]) if evs else iso(""), items))

def build_schedule2():
    import subprocess as sp
    cfg = get_sched()
    res = {"cron": "", "crond": False, "next": "", "in_secs": None, "label": ""}
    try:
        res["crond"] = sp.run(["pgrep", "-x", "crond"], capture_output=True, timeout=5).returncode == 0
    except Exception:
        pass
    now = time.time(); best = None; days = []
    for d in range(7):
        e = (cfg.get("days") or {}).get(str(d)) or {}
        if not e.get("on"):
            continue
        h, m = int(e.get("h", 0)), int(e.get("m", 0))
        days.append(DAY_NAMES[d])
        for k in range(0, 9):
            t = time.localtime(now + k * 86400)
            ts = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
            if ts > now and (t.tm_wday + 1) % 7 == d:
                if best is None or ts < best[0]:
                    best = (ts, d, h, m)
                break
    try:
        tab = sp.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        tab = ""
    if best and any("run_video.sh" in l and not l.lstrip().startswith("#") for l in tab.splitlines()):
        res["cron"] = "1"; res["in_secs"] = int(best[0] - now); res["days"] = days
        res["next"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(best[0]))
        res["label"] = "%s %d:%02d %s" % (DAY_NAMES[best[1]], (best[2] % 12) or 12, best[3], "ص" if best[2] < 12 else "م")
    return res



def _resolve_final_path(job, st=None):
    """يرجّع مسار الفيديو النهائي من مصادر متعددة، أو None."""
    import glob
    fp = job.get("final_path")
    if isinstance(fp, str) and os.path.isfile(fp):
        return fp
    f = job.get("final")
    if isinstance(f, str) and os.path.isfile(f):
        return f
    _wf = os.path.join(BASE, "work", "final.mp4")
    if job.get("final") is True and os.path.isfile(_wf):
        return _wf
    try:
        h = read_json(os.path.join(BASE, "history.json"), []) or []
        for rec in reversed(h[-5:]):
            for key in ("saved", "output_path", "final_path"):
                p = rec.get(key)
                if (isinstance(p, str) and os.path.isfile(p)
                        and p.lower().endswith((".mp4", ".mov", ".mkv", ".webm"))):
                    return p
    except Exception:
        pass
    work = os.path.join(BASE, "work")
    for pat in ("final.mp4", "final_*.mp4", "*/final*.mp4"):
        hits = sorted(glob.glob(os.path.join(work, pat)),
                      key=os.path.getmtime, reverse=True)
        if hits:
            return hits[0]
    for d in ("~/storage/movies", "~/storage/downloads"):
        d = os.path.expanduser(d)
        if os.path.isdir(d):
            try:
                files = [os.path.join(d, x) for x in os.listdir(d) if x.endswith(".mp4")]
                files.sort(key=os.path.getmtime, reverse=True)
                if files:
                    return files[0]
            except OSError:
                pass
    return None


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_bytes(self, data, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_audio(self, data):
        size, start, end, code = len(data), 0, len(data) - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            try:
                a, b = rng[6:].split(",")[0].split("-")
                if a:
                    start = int(a)
                    end = min(int(b), size - 1) if b else size - 1
                else:
                    start = max(0, size - int(b))
                if 0 <= start <= end:
                    code = 206
                else:
                    start, end = 0, size - 1
            except ValueError:
                start, end = 0, size - 1
        part = data[start:end + 1]
        self.send_response(code)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Content-Length", str(len(part)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(part)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _proxy_manual(self):
        prefix = "/quran-manual"
        suffix = self.path[len(prefix):]
        if not suffix:
            suffix = "/"
        url = "http://127.0.0.1:8769" + suffix
        body = None
        headers = {}
        if self.command == "POST":
            length = min(int(self.headers.get("Content-Length", "0")), 1000000)
            body = self.rfile.read(length)
            headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
        req = urllib.request.Request(url, data=body, headers=headers, method=self.command)
        try:
            response = urllib.request.urlopen(req, timeout=60)
            code = response.status
            ctype = response.headers.get("Content-Type", "application/octet-stream")
            data = response.read()
            for src, dst in (
                (b'"/api/', b'"/quran-manual/api/'),
                (b'"/media/', b'"/quran-manual/media/'),
                (b'"/edited/', b'"/quran-manual/edited/'),
            ):
                data = data.replace(src, dst)
            response.close()
        except urllib.error.HTTPError as e:
            code = e.code
            ctype = e.headers.get("Content-Type", "application/json")
            data = e.read()
            e.close()
        except Exception as e:
            return self.send_json({"error": "تعذر الاتصال بأداة القص: " + str(e)[:160]}, 502)

        if "text/html" in ctype:
            html = data.decode("utf-8", errors="replace")
            html = html.replace('"/api/', '"/quran-manual/api/')
            html = html.replace('"/media/', '"/quran-manual/media/')
            html = html.replace('"/edited/', '"/quran-manual/edited/')
            data = html.encode("utf-8")

        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if self.path.split("?")[0].startswith("/api/ab/"):
            return adhkar_bg.handle(self, "GET")
        if path.startswith("/api/qb/"):
            return quote_lib.handle(self, "GET")
        if path == "/smart" or path.startswith("/api/smart/"):
            return smart_sched.handle(self, "GET")
        if path == "/stats" or path.startswith("/api/st/"):
            return stats_lib.handle(self, "GET")
        if path == "/quran-manual" or path.startswith("/quran-manual/"):
            return self._proxy_manual()

        if path == "/api/adhkar_preview":
            try:
                from urllib.parse import parse_qs
                q = parse_qs(self.path.partition("?")[2])
                out = os.path.join(BASE, "adhkar_preview.png")
                subprocess.run([sys.executable, os.path.join(BASE, "adhkar_manual.py"), "--cat", str(int(q["cat"][0])),
                                "--dhikr", str(int(q["dhikr"][0])), "--preview", out], cwd=BASE, check=True, capture_output=True, timeout=90)
                with open(out, "rb") as f:
                    return self.send_bytes(f.read(), "image/png")
            except Exception as e:
                err = getattr(e, "stderr", None)
                return self.send_json({"error": (err.decode("utf-8", "replace")[-300:] if err else str(e)[:200])}, 400)

        if path == "/adhkar":
            return self.send_bytes(open(os.path.join(BASE,"adhkar_ui.html"),"rb").read(), "text/html; charset=utf-8")
        if path == "/":
            self.send_bytes(HTML.encode("utf-8"), "text/html; charset=utf-8")

        elif path == "/events":
            self.send_bytes(events_html().encode("utf-8"), "text/html; charset=utf-8")

        elif path == "/feed.xml":
            self.send_bytes(events_atom().encode("utf-8"), "application/atom+xml; charset=utf-8")

        elif path == "/sw.js":
            self.send_bytes(SW_JS.encode("utf-8"), "application/javascript")

        elif path == "/api/status":
            status = {"result": "idle", "stage": "", "percent": 0, "title": ""}
            job = (read_json(STATE_FILE, {}) or {}).get("job") or {}
            if job:
                status["title"] = job.get("title", "")
                if job.get("uploaded"):
                    status.update(result="done", stage="تم", percent=100)
                elif job.get("final"):
                    status.update(result="running", stage="جاري الرفع أو الحفظ", percent=90)
                else:
                    status.update(result="running", stage="جاري التوليد", percent=50)
            rc = None if process is None else process.poll()
            if is_running():
                status["result"] = "running"
                if not status["stage"]:
                    status.update(stage="جاري البدء", percent=5)
            elif process is not None and rc is not None and rc > 0:
                status.update(result="error", stage="فشل - راجع السجل")
            elif process is not None and rc == 0:
                status.update(result="done", stage="تم", percent=100)
            elif status["result"] == "running":
                status.update(result="idle", stage="", percent=0)
            self.send_json(status)

        elif path == "/api/stages":
            self.send_json(cached("stages", 1.0, build_stages))
        elif path == "/api/net":
            self.send_json({"mbps": _net_speed()})
        elif path == "/api/adhkar_audio":
            try:
                query = self.path.split("?", 1)[1] if "?" in self.path else ""
                cat = parse_qs(query).get("cat", [""])[0]
                data = adhkar_api.audio_bytes(cat) if adhkar_api else None
                if not data:
                    return self.send_json({"error": "ملف الصوت غير متاح"}, 404)
                self.send_audio(data)
            except Exception as e:
                self.send_json({"error": "تعذر تحميل صوت الذكر: " + str(e)[:100]}, 502)
        elif path == "/api/adhkar_job":
            p = ADKPROC.get("p")
            rc = p.poll() if p is not None else None
            running = p is not None and rc is None
            started = float(ADKPROC.get("started") or 0)
            try:
                with open(ADKLOG, encoding="utf-8", errors="replace") as f:
                    job_log = f.read()[-8000:]
            except Exception:
                job_log = ""
            self.send_json({
                "running": running,
                "result": "running" if running else (
                    "done" if rc == 0 else (
                        "error" if rc is not None else "idle"
                    )
                ),
                "cat": ADKPROC.get("cat"),
                "dhikr": ADKPROC.get("dhikr"),
                "platforms": [],
                "started": started,
                "elapsed": int(max(0, time.time() - started)) if started else 0,
                "exit_code": rc,
                "log": job_log
            })
        elif path == "/api/adhkar_scheduler_status":
            self.send_json(adhkar_scheduler_status())
        elif path == "/api/adhkar_platforms":
            self.send_json(adhkar_platforms())
        elif path == "/api/adhkar_get":
            self.send_json(adhkar_api.handle(self.path) if adhkar_api else {"error": "no module"})
        elif path == "/api/adhkar_items":
            self.send_json(adhkar_api.handle(self.path) if adhkar_api else {"error": "no module"})
        elif path == "/api/sched_get":
            self.send_json(get_sched())
        elif path == "/api/qsched_get":
            c = read_json(QSCHED_FILE, {}) or {}
            c["crond"] = subprocess.run(["pgrep", "-x", "crond"], capture_output=True).returncode == 0
            self.send_json(c)
        elif path == "/api/quran_reciters":
            try:
                import mp3quran
                self.send_json({"recordings": mp3quran.recordings()})
            except Exception as e:
                self.send_json({"error": "تعذر تحميل تسجيلات MP3Quran: " + str(e)[:120]}, 503)
        elif path == "/api/quran_preview_audio":
            try:
                import mp3quran
                name = parse_qs(self.path.split("?", 1)[1]).get("file", [""])[0]
                if (not name.startswith("mp3quran_preview_read")
                        or not name.endswith(".mp3")
                        or os.path.basename(name) != name):
                    return self.send_json({"error": "اسم ملف غير صالح"}, 400)
                root = os.path.realpath(mp3quran.WORK)
                target = os.path.realpath(os.path.join(root, name))
                if os.path.commonpath([root, target]) != root or not os.path.isfile(target):
                    return self.send_json({"error": "ملف المعاينة غير موجود"}, 404)
                with open(target, "rb") as f:
                    self.send_audio(f.read())
            except Exception as e:
                self.send_json({"error": "تعذر قراءة المعاينة: " + str(e)[:100]}, 400)
        elif path == "/api/quran_status":
            run = QPROC["p"] is not None and QPROC["p"].poll() is None
            try:
                tail = open(QLOG, encoding="utf-8", errors="ignore").read().strip().splitlines()[-3:]
            except Exception:
                tail = []
            self.send_json({"running": run, "log": " | ".join(x[:150] for x in tail)})
        elif path == "/api/key_refresh":
            try:
                import keys_check
                result = keys_check.refresh_now()
                _cache.pop("keys", None)
                if result.get("error"):
                    self.send_json({"ok": False, "error": result["error"]}, 502)
                else:
                    self.send_json({"ok": True})
            except Exception as e:
                _cache.pop("keys", None)
                self.send_json({"ok": False, "error": "فشل فحص المفاتيح", "msg": str(e)[:160]}, 500)
        elif path == "/api/keys":
            self.send_json(cached("keys", 5.0, build_keys))
        elif path == "/api/problems":
            self.send_json(cached("problems", 2.0, build_problems))
        elif path == "/upload-errors":
            self.send_bytes(_upload_errors_html().encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/upload_status":
            st = read_json(STATE_FILE, {}) or {}
            job = st.get("job") or {}
            final = _resolve_final_path(job, st)
            status = {
                "has_job": bool(job),
                "title": job.get("title", ""),
                "final_exists": bool(final and isinstance(final, str) and os.path.exists(final)),
                "final_path": final if isinstance(final, str) else None,
                "platforms": {
                    "youtube":   {"done": bool(job.get("video_id")),
                                  "uncertain": bool(job.get("yt_upload_uncertain"))},
                    "facebook":  {"done": bool(job.get("fb_video_id")),
                                  "uncertain": bool(job.get("fb_upload_uncertain"))},
                    "tiktok":    {"done": bool(job.get("tiktok_done")),
                                  "uncertain": bool(job.get("tiktok_upload_uncertain"))},
                    "instagram": {"done": bool(job.get("ig_media_id")),
                                  "uncertain": bool(job.get("ig_publish_uncertain"))},
                },
            }
            self.send_json(status)
        elif path == "/api/tests":
            try:
                out = subprocess.run(
                    ["bash", os.path.join(BASE, "run_tests_safe.sh")],
                    cwd=BASE, capture_output=True, text=True, timeout=240
                )
                self.send_json({
                    "ok": out.returncode == 0,
                    "rc": out.returncode,
                    "stdout": out.stdout[-12000:],
                    "stderr": out.stderr[-2000:],
                })
            except subprocess.TimeoutExpired:
                self.send_json({"ok": False, "error": "timeout 240s"}, 504)
            except Exception as e:
                self.send_json({"ok": False, "error": str(e)[:200]}, 500)
        elif path == "/api/history":
            h = read_json(HIST_FILE, []) or []
            items = []
            for r in reversed(h):
                r = dict(r)
                r.pop("job", None)
                items.append(r)
            self.send_json({"items": items})

        elif path == "/api/quote_sched_get":
            c = read_json(QUOTE_SCHED_FILE, {}) or {}
            self.send_json(c)
        elif path == "/api/schedule":
            self.send_json(build_schedule2())
        elif path == "/api/log":
            if os.path.exists(LOG_FILE):
                with open(LOG_FILE, "rb") as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 4000))
                    data = f.read()
            else:
                data = b"No logs yet."
            self.send_bytes(data, "text/plain; charset=utf-8")

        else:
            self.send_json({"error": "not found"}, 404)

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            return None

    def do_POST(self):
        path = self.path.split("?")[0]
        if self.path.split("?")[0].startswith("/api/ab/"):
            return adhkar_bg.handle(self, "POST")
        if path.startswith("/api/qb/"):
            return quote_lib.handle(self, "POST")
        if path == "/smart" or path.startswith("/api/smart/"):
            return smart_sched.handle(self, "POST")
        if path == "/stats" or path.startswith("/api/st/"):
            return stats_lib.handle(self, "POST")
        if path == "/quran-manual" or path.startswith("/quran-manual/"):
            return self._proxy_manual()

        if path in ("/api/start", "/api/redo"):
            data = self.read_body()
            if data is None:
                return self.send_json({"error": "bad request"}, 400)
            with START_LOCK:
                if ((process is not None and process.poll() is None) or lock_pid() is not None or scheduled_main_running()):
                    return self.send_json({"error": "busy",
                                           "msg": "فيه فيديو شغال بالفعل؛ انتظر انتهاءه أو استخدم زر إيقاف"}, 409)

                state = read_json(STATE_FILE, {}) or {}
                job = state.get("job") or {}
                incomplete = bool(job) and (
                    not job.get("uploaded")
                    or bool(job.get("history_pending"))
                    or any(job.get(k) for k in (
                        "yt_upload_uncertain",
                        "fb_upload_uncertain",
                        "tiktok_upload_uncertain",
                        "ig_publish_uncertain",
                        "ig_upload_uncertain",
                    )) or bool(job.get("drive_cleanup_pending"))
                )
                if incomplete:
                    return self.send_json({
                        "error": "incomplete_job",
                        "msg": "هناك مهمة سابقة غير مكتملة؛ أكملها أو استخدم زر إيقاف لمسح حالتها قبل بدء مهمة جديدة"
                    }, 409)

                cfg = {
                    "mode": data.get("mode", "auto"),
                    "topic": (data.get("topic") or "").strip(),
                    "scenes": to_int(data.get("scenes"), 10),
                    "minutes": to_float(data.get("minutes"), 5),
                    "save_local": bool(data.get("save_local", True)),
                    "upload_yt": bool(data.get("upload_yt", True)),
                    "upload_facebook": bool(data.get("upload_facebook", True)),
                    "upload_tiktok": bool(data.get("upload_tiktok", False)),
                    "upload_instagram": bool(data.get("upload_instagram", False)),
                }
                if path == "/api/redo":
                    rid = data.get("id")
                    h = read_json(HIST_FILE, []) or []
                    rec = next((x for x in h if str(x.get("id")) == str(rid)), None)
                    if not rec:
                        return self.send_json({"error": "not found", "msg": "الفيديو غير موجود في السجل"}, 404)
                    cfg["redo_id"] = rec["id"]
                    cfg["mode"] = "redo"
                    cfg["topic"] = ""
                    cfg["scenes"] = rec.get("scenes") or cfg["scenes"]
                start_job(cfg)
                self.send_json({"status": "started"})

        elif path == "/api/retry_upload":
            data = self.read_body() or {}
            platform = str(data.get("platform") or "").strip()
            if platform not in ("youtube", "facebook", "tiktok", "instagram"):
                return self.send_json({"error": "platform غير صالح"}, 400)
            st = read_json(STATE_FILE, {}) or {}
            job = st.get("job") or {}
            final = _resolve_final_path(job, st)
            if not job or not final or not isinstance(final, str) or not os.path.exists(final):
                return self.send_json({"error": "الفيديو الأصلي مش موجود"}, 400)
            # حماية: لو الفيديو اترفع فعلاً، احفظ id في السجل قبل المسح
            existing = None
            if platform == "youtube":
                existing = job.get("video_id")
            elif platform == "facebook":
                existing = job.get("fb_video_id")
            elif platform == "tiktok":
                existing = job.get("tiktok_done")
            elif platform == "instagram":
                existing = job.get("ig_media_id")
            if existing:
                try:
                    from core.upload_log import log_upload_error
                    log_upload_error(
                        platform, job, None, "retry_overwrite",
                        "manual retry overwrote existing id=%r" % existing,
                        extra={"recoverable_id": str(existing)},
                    )
                except Exception:
                    pass

            # امسح علم uncertainty عشان المحاولة تسمح
            for k in ("yt_upload_uncertain", "fb_upload_uncertain",
                      "tiktok_upload_uncertain", "ig_publish_uncertain",
                      "ig_upload_uncertain"):
                job.pop(k, None)
            if platform == "youtube":
                job.pop("video_id", None)
            elif platform == "facebook":
                job.pop("fb_video_id", None)
            elif platform == "tiktok":
                job.pop("tiktok_done", None)
            elif platform == "instagram":
                job.pop("ig_media_id", None)
            write_json(STATE_FILE, st)
            try:
                from core.upload_orchestrator import upload_one

                def _save_cb(s):
                    write_json(STATE_FILE, s)

                ok = upload_one(platform, job, final, st, _save_cb)
                st = read_json(STATE_FILE, {}) or st
                st["job"] = job
                write_json(STATE_FILE, st)
                self.send_json({"ok": bool(ok), "platform": platform})
            except Exception as e:
                self.send_json({"error": str(e)[:300]}, 500)
        elif path == "/api/key_expiry":
            data = self.read_body() or {}
            name = str(data.get("name") or "")[:120]
            date = str(data.get("date") or "").strip()
            if not name:
                return self.send_json({"error": "bad request"}, 400)
            exp = read_json(EXP_FILE, {}) or {}
            if date:
                try:
                    time.strptime(date, "%Y-%m-%d")
                except ValueError:
                    return self.send_json({"error": "bad date", "msg": "اكتب التاريخ بصيغة 2026-12-31"}, 400)
                exp[name] = date
            else:
                exp.pop(name, None)
            write_json(EXP_FILE, exp)
            _cache.pop("keys", None)
            self.send_json({"status": "ok"})

        elif path == "/api/sched_set":
            data = self.read_body()
            try:
                days = {}
                for d in range(7):
                    e = (data.get("days") or {}).get(str(d)) or {}
                    h, m = int(e.get("h", 0)), int(e.get("m", 0))
                    assert 0 <= h <= 23 and 0 <= m <= 59
                    days[str(d)] = {"on": bool(e.get("on")), "h": h, "m": m, "mins": max(0.0, min(60.0, float(e.get("mins") or 0))), "yt": bool(e.get("yt", True)), "fb": bool(e.get("fb")), "tt": bool(e.get("tt"))}
                cfg = {"days": days}
            except Exception:
                return self.send_json({"error": "قيم غير صحيحة"}, 400)
            with open(SCHED_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            try:
                apply_cron(cfg)
            except Exception as e:
                return self.send_json({"error": "تعذر تحديث الجدولة: " + str(e)[:60]}, 500)
            self.send_json({"ok": True})
        elif path == "/api/quran_preview":
            data = self.read_body()
            try:
                import mp3quran
                s = int(data["surah"])
                a = int(data["from"])
                b = int(data["to"])
                rec = data["reciter"]
                path = mp3quran.clip_range(rec, s, a, b)
                self.send_json({"ok": True, "url": "/api/quran_preview_audio?file=" + os.path.basename(path)})
            except Exception as e:
                self.send_json({"error": "تعذر تجهيز المعاينة: " + str(e)[:140]}, 400)
        elif path == "/api/quran":
            data = self.read_body()
            try:
                s = int(data["surah"]); a = int(data["from"]); b = int(data["to"])
                rec = data["reciter"]
                assert 1 <= s <= 114 and 1 <= a <= b and b - a < 15
                import mp3quran
                mp3quran.validate_range(rec, s, a, b)
            except Exception as e:
                return self.send_json({"error": "بيانات أو توقيتات غير صالحة: " + str(e)[:120]}, 400)
            if QPROC["p"] is not None and QPROC["p"].poll() is None:
                return self.send_json({"error": "فيه فيديو قرآن شغال بالفعل"}, 409)
            if data.get("save") is False and not (data.get("fb") or data.get("yt") or data.get("tt") or data.get("ig")):
                return self.send_json({"error": "فعّل حفظ على الجهاز أو اختر منصة نشر"}, 400)
            QPROC["t0"] = time.time()
            QPROC["p"] = subprocess.Popen(
                [sys.executable, "-u", os.path.join(BASE, "quran_video.py"), str(s), str(a), str(b), rec] + (["--fb"] if data.get("fb") else []) + (["--yt"] if data.get("yt") else []) + (["--tt"] if data.get("tt") else []) + (["--ig"] if data.get("ig") else []) + (["--nosave"] if data.get("save") is False else []),
                cwd=BASE, stdout=open(QLOG, "w"), stderr=subprocess.STDOUT)
            self.send_json({"ok": True})
        elif path == "/api/adhkar_generate":
            data = self.read_body()
            try:
                if not isinstance(data, dict) or not adhkar_api:
                    raise ValueError("بيانات التوليد غير صالحة")
                cat = int(data.get("cat"))
                dhikr = int(data.get("dhikr"))

                library = adhkar_api.items(cat)
                if not any(x["id"] == dhikr for x in library["items"]):
                    raise ValueError("الذكر غير موجود في التصنيف")

                oldp = ADKPROC.get("p")
                if oldp is not None and oldp.poll() is None:
                    return self.send_json({"error": "يوجد فيديو أذكار قيد التوليد بالفعل"}, 409)

                cmd = [
                    sys.executable, "-u",
                    os.path.join(BASE, "adhkar_manual.py"),
                    "--cat", str(cat), "--dhikr", str(dhikr),
                    "--platforms", ",".join(k for k in ("yt", "fb", "ig", "tt") if k in (data.get("platforms") or []))
                ]
                with open(ADKLOG, "w", encoding="utf-8") as log:
                    proc = subprocess.Popen(
                        cmd, cwd=BASE, stdout=log, stderr=subprocess.STDOUT
                    )
                ADKPROC.update(
                    p=proc, cat=cat, dhikr=dhikr,
                    platforms=[], started=time.time()
                )
                return self.send_json({
                    "ok": True,
                    "message": "بدأت العملية، تابع الحالة تحت"
                })
            except Exception as e:
                return self.send_json({"error": str(e)[:160]}, 400)

        elif path == "/api/adhkar_platforms":
            data = self.read_body()
            self.send_json(adhkar_platforms(data) if isinstance(data, dict) else {"error": "bad"})
        elif path == "/api/adhkar_set":
            data = self.read_body()
            if data is None:
                return self.send_json({"error": "bad request"}, 400)
            result = adhkar_api.handle(self.path, data) if adhkar_api else {"error": "no module"}
            self.send_json(result, 200 if result.get("ok") else 400)
        elif path == "/api/adhkar_scheduler_start":
            ok, message = adhkar_scheduler_start()
            self.send_json(
                {"ok": ok, "message": message,
                 "scheduler": adhkar_scheduler_status()},
                200 if ok else 409
            )
        elif path == "/api/adhkar_scheduler_stop":
            status = adhkar_scheduler_stop()
            self.send_json({
                "ok": True,
                "message": "تم إيقاف الجدولة؛ قد ينتهي الفيديو الجاري فقط",
                "scheduler": status
            })

        elif path == "/api/quote":
            if QUOTEPROC["p"] is not None and QUOTEPROC["p"].poll() is None:
                return self.send_json({"error": "عملية توليد الحكم شغالة بالفعل"}, 409)
            try:
                logf = open(QUOTE_LOG, "w", encoding="utf-8")
                proc = subprocess.Popen([sys.executable, "-u", "quote_auto.py"], cwd=BASE, stdout=logf, stderr=subprocess.STDOUT)
                QUOTEPROC["p"] = proc
                return self.send_json({"ok": True, "msg": "بدأ توليد الحكمة"})
            except Exception as e:
                return self.send_json({"error": str(e)[:100]}, 500)

        elif path == "/api/quote_sched_set":
            data = self.read_body()
            try:
                days = {}
                for d in range(7):
                    e = data.get("days", {}).get(str(d)) or {}
                    h, m = int(e.get("h", 10)), int(e.get("m", 0))
                    assert 0 <= h <= 23 and 0 <= m <= 59
                    days[str(d)] = {"on": bool(e.get("on")), "h": h, "m": m}
                cfg = {"days": days}
            except Exception:
                return self.send_json({"error": "قيم غير صحيحة"}, 400)
            write_json(QUOTE_SCHED_FILE, cfg)
            try:
                out = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
                keep = [l for l in out.splitlines() if l.strip() and "quote_cron.sh" not in l]
                for d in range(7):
                    e = days[str(d)]
                    if e["on"]:
                        keep.append(f"{e['m']} {e['h']} * * {d} {BASE}/quote_cron.sh")
                subprocess.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True, timeout=10, check=True)
            except Exception as e:
                return self.send_json({"error": "تعذر تحديث الجدولة: " + str(e)[:60]}, 500)
            self.send_json({"ok": True})
        elif path == "/api/notify":
            data = self.read_body() or {}
            msg = str(data.get("msg", ""))[:300]
            try:
                subprocess.Popen(["termux-notification", "--title", "AutoVideo", "--content", msg,
                                  "--priority", "high", "--sound", "--vibrate", "400,200,400"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            self.send_json({"ok": True})
        elif path == "/api/qsched_set":
            data = self.read_body()
            try:
                import quran_auto
                s, a, n = int(data["surah"]), int(data["ayah"]), int(data["count"])
                assert 1 <= s <= 114 and 1 <= a <= quran_auto.AYAT[s - 1] and 1 <= n <= 15
                import mp3quran
                if not data.get("random"):
                    mp3quran.resolve(data["reciter"])
                days = {}
                for d in range(7):
                    e = data["days"][str(d)]
                    h, m = int(e["h"]), int(e["m"])
                    assert 0 <= h <= 23 and 0 <= m <= 59
                    days[str(d)] = {"on": bool(e["on"]), "h": h, "m": m, "mins": max(0, min(30, float(e.get("mins") or 0))), "save": bool(e.get("save")), "fb": bool(e.get("fb")), "yt": bool(e.get("yt")), "tt": bool(e.get("tt"))}
                cfg = {"surah": s, "ayah": a, "count": n, "reciter": data["reciter"], "days": days}
                for k in ("save", "fb", "yt", "tt", "random"):
                    cfg[k] = bool(data.get(k))
            except Exception:
                return self.send_json({"error": "راجع السورة والآية وعدد الآيات (من 1 لـ 15) والمواعيد"}, 400)
            if any(days[k]["on"] and not (days[k]["save"] or days[k]["fb"] or days[k]["yt"] or days[k]["tt"]) for k in days):
                return self.send_json({"error": "اختار حفظ على الجهاز أو منصة نشر"}, 400)
            try:
                out = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
                keep = [l for l in out.splitlines() if l.strip() and "quran_cron.sh" not in l]
                keep += ["%d %d * * %d %s/quran_cron.sh" % (days[str(d)]["m"], days[str(d)]["h"], d, BASE)
                         for d in range(7) if days[str(d)]["on"]]
                write_json(QSCHED_FILE, cfg)
                subprocess.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True, timeout=10, check=True)
            except Exception as e:
                return self.send_json({"error": "تعذر تحديث الجدولة: " + str(e)[:60]}, 500)
            self.send_json({"ok": True})
        elif path == "/api/quran_stop":
            if quran_running():
                kill_quran()
                try:
                    open(QLOG, "a", encoding="utf-8").write("\n--- STOPPED ---\n")
                except Exception:
                    pass
            _cache.clear()
            self.send_json({"ok": True})
        elif path == "/api/stop":
            if quran_running() and not main_running():   # القرآن بس: منلمسش الفيديو العادي
                kill_quran()
                try:
                    open(QLOG, "a", encoding="utf-8").write("\n--- STOPPED ---\n")
                except Exception:
                    pass
                _cache.clear()
                return self.send_json({"status": "stopped"})
            kill_any()
            kill_quran()
            try:
                open(LOG_FILE, "a", encoding="utf-8").write("\n--- STOPPED ---\n")
            except Exception:
                pass
            reset_state()
            _cache.clear()
            self.send_json({"status": "stopped"})

        else:
            self.send_json({"error": "not found"}, 404)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


HTML = open(os.path.join(BASE, "ui.html"), encoding="utf-8").read()
QPOP = open(os.path.join(BASE, "quote_popup.html"), encoding="utf-8").read()
QPOP += "<script>(function(){var done=false;function mk(){if(done)return;var els=[].slice.call(document.querySelectorAll('button,a,div'));\n var b=els.filter(function(e){return e.children.length<=3&&/الإشعارات/.test(e.textContent)&&e.textContent.length<30}).pop();if(!b)return;\n var row=b.parentNode,host=row.parentNode;var n=b.cloneNode(true);n.removeAttribute('id');n.removeAttribute('onclick');n.innerHTML='📊 احصائيات';\n n.style.cssText=(b.style.cssText||'')+';width:100%;margin-top:12px;background:linear-gradient(135deg,#00c6ff,#7b61ff);color:#fff;border:0;border-radius:24px;padding:18px;font-size:22px;font-weight:bold;cursor:pointer;display:block;box-sizing:border-box';\n n.onclick=function(){location.href='/stats'};n.id='stbtn';host.insertBefore(n,row.nextSibling);done=true;\n function bd(){fetch('/api/st/badge').then(function(r){return r.json()}).then(function(d){n.innerHTML='📊 احصائيات'+(d.n?' ⚠ '+d.n:'')}).catch(function(){})}bd();setInterval(bd,60000)}\n setInterval(function(){try{mk()}catch(e){}},1500)})();</script>"
QPOP += '<a href="/smart" style="position:fixed;left:10px;bottom:70px;z-index:9999;background:#6a4dff;color:#fff;padding:10px 14px;border-radius:24px;text-decoration:none;font-size:15px">🧠 الجدولة الذكية</a>'
# زر الاختبارات + زر أخطاء الرفع (يُضافان ديناميكيًا للصفحة الرئيسية)
_EXTRA_UI = (
    "<script>(function(){var done=false;"
    "function findBtn(re){"
    "  var els=[].slice.call(document.querySelectorAll('button'));"
    "  return els.filter(function(e){return re.test(e.textContent)&&e.textContent.length<40}).pop();"
    "}"
    "function mk(){"
    "  if(done)return;"
    "  var b=findBtn(/الإشعارات/);if(!b)return;"
    "  var row=b.parentNode,host=row.parentNode;"
    # زر الاختبارات
    "  var t=b.cloneNode(true);t.removeAttribute('id');t.removeAttribute('onclick');"
    "  t.innerHTML='🧪 اختبارات';"
    "  t.style.cssText=(b.style.cssText||'')+';background:linear-gradient(135deg,#ff9800,#ff5722);color:#fff';"
    "  t.id='testbtn';"
    "  t.onclick=function(){"
    "    t.disabled=true;t.innerHTML='⏳...';"
    "    fetch('/api/tests').then(function(r){return r.json()}).then(function(d){"
    "      var lines=(d.stdout||'').split('\\n');"
    "      var tail=lines.slice(-15).join('\\n');"
    "      alert('نتيجة الاختبارات:\\n'+(d.ok?'✅':'❌')+' rc='+d.rc+'\\n\\n'+tail);"
    "      t.innerHTML=d.ok?'✅ اختبارات':'❌ اختبارات';t.disabled=false;"
    "    }).catch(function(e){alert('فشل: '+e);t.innerHTML='🧪 اختبارات';t.disabled=false;})"
    "  };"
    "  host.insertBefore(t,row.nextSibling);"
    # زر أخطاء الرفع
    "  var e=b.cloneNode(true);e.removeAttribute('id');e.removeAttribute('onclick');"
    "  e.innerHTML='🔍 أخطاء الرفع';"
    "  e.style.cssText=(b.style.cssText||'')+';background:linear-gradient(135deg,#e53935,#c62828);color:#fff';"
    "  e.id='errbtn';"
    "  e.onclick=function(){location.href='/upload-errors'};"
    "  host.insertBefore(e,row.nextSibling);"
    "  done=true;"
    "}"
    "setInterval(function(){try{mk()}catch(e){}},1500);"
    "})();</script>"
)
HTML = HTML.replace("</body>", QPOP + "</body>", 1) if "</body>" in HTML else HTML + QPOP

# صفحة عرض أخطاء الرفع
def _upload_errors_html():
    import html
    from core.upload_log import tail_errors
    rows = ""
    for e in reversed(tail_errors(100)):
        rows += (
            '<div style="border:1px solid #444;border-radius:8px;padding:10px;margin:8px 0;'
            'background:#1a1a1a;color:#ddd;font-family:monospace;font-size:13px">'
            '<div><b>%s</b> — %s — HTTP %s</div>'
            '<div style="color:#f88">%s</div>'
            '<div style="color:#aaa;font-size:11px;margin-top:4px">%s</div>'
            '</div>'
        ) % (
            html.escape(str(e.get("platform", "?"))),
            html.escape(str(e.get("ts", ""))),
            html.escape(str(e.get("http_code", "-"))),
            html.escape((e.get("reason") or "")[:200]),
            html.escape((e.get("body") or "")[:300]),
        )
    return ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>أخطاء الرفع</title></head>'
            '<body style="font-family:sans-serif;padding:12px;background:#0e0e0e">'
            '<h2 style="color:#fff">🔍 أخطاء الرفع (آخر 100)</h2>'
            '<a href="/" style="color:#4f8cff;text-decoration:none">← رجوع للرئيسية</a>'
            '<div style="margin-top:16px">' + (rows or '<p style="color:#888">لا توجد أخطاء مسجلة.</p>') + '</div>'
            '</body></html>')

if __name__ == "__main__":
    print(f"🚀 اللوحة شغالة على: http://127.0.0.1:{PORT}")
    try:
        subprocess.run(
            ["true"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass
    smart_sched.start()
    stats_lib.start()
    Server(("0.0.0.0", PORT), Handler).serve_forever()

# fixquran-v1

# fixquran-v2

# fixquran-v4

# fixquran-v5
