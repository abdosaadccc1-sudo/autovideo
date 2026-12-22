# smart_sched.py - المنسّق الذكي: يوزّع الحكم/الأذكار/القرآن/الفيديو/الشورت على مدار اليوم
"""المنسّق الذكي: يوزّع الحكم والأذكار والقرآن والفيديو والشورت على مدار اليوم."""
import os, sys, json, time, random, datetime, threading, subprocess, urllib.request, urllib.error

from autovideo import config

BASE = config.BASE
PORT = 8767
CFGF = os.path.join(BASE, "smart_cfg.json")
STF = os.path.join(BASE, "smart_state.json")
LOGF = os.path.join(BASE, "smart.log")
PRAYF = os.path.join(BASE, "smart_prayer.json")
STOP = threading.Event(); LOCK = threading.RLock()
BUSY = {"until": 0}
QREC = ["Abdul_Basit_Murattal_192kbps", "Husary_128kbps", "Minshawy_Murattal_128kbps", "Maher_AlMuaiqly_64kbps", "Alafasy_128kbps"]
QSEL = [(67, 1, 15), (36, 1, 12), (55, 1, 13), (2, 255, 255), (112, 1, 4), (113, 1, 5), (114, 1, 6), (1, 1, 7),
        (94, 1, 8), (93, 1, 11), (103, 1, 3), (2, 285, 286), (59, 22, 24), (97, 1, 5), (99, 1, 8), (78, 1, 15)]

# اسم الخانة: (نوع, مرجع التوقيت, إزاحة بالدقايق, وصف)
# المراجع: fajr dhuhr asr maghrib isha أو HH:MM ثابت
SLOTS = {
    "adhkar_morning": ("adhkar", "fajr", 40, "أذكار الصباح (ريل + قصة)"),
    "quran_morning":  ("quran", "fajr", 80, "قرآن بعد الفجر"),
    "quote_1":        ("quote", "09:45", 0, "حكمة صباحية"),
    "short_1":        ("short", "11:40", 0, "شورت/ريل"),
    "quote_2":        ("quote", "dhuhr", 35, "حكمة بعد الظهر"),
    "adhkar_evening": ("adhkar", "asr", 30, "أذكار المساء (ريل + قصة)"),
    "quote_3":        ("quote", "maghrib", 50, "حكمة المغرب"),
    "short_2":        ("short", "20:00", 0, "شورت/ريل ذروة المساء"),
    "video_long":     ("video", "21:00", 0, "فيديو طويل (ذروة المشاهدة)"),
    "quran_night":    ("quran", "22:40", 0, "قرآن ليلي"),
    "adhkar_sleep":   ("adhkar", "23:30", 0, "أذكار النوم"),
}
DEFAULT = {"enabled": False, "dry_run": True, "jitter": 12, "min_gap": 40, "window": 45,
           "on": {k: True for k in SLOTS},
           "plat": {"video": ["yt", "fb"], "short": ["yt", "fb", "tt", "ig"], "quran": ["yt", "fb", "tt", "ig"], "quote": ["fb", "ig"]}}

def log(m):
    line = "%s %s" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), m)
    print("[smart]", line, flush=True)
    try: open(LOGF, "a", encoding="utf-8").write(line + "\n")
    except Exception: pass
def rj(p, d):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d
def wj(p, o):
    tmp = p + ".tmp"; json.dump(o, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, p)
def cfg():
    c = json.loads(json.dumps(DEFAULT)); u = rj(CFGF, {})
    for k, v in u.items():
        if isinstance(v, dict) and isinstance(c.get(k), dict): c[k].update(v)
        else: c[k] = v
    return c

# ---- مواقيت الصلاة (القاهرة) ----
def prayers(day):
    ds = day.isoformat(); c = rj(PRAYF, {})
    if ds in c: return c[ds]
    try:
        u = "https://api.aladhan.com/v1/timingsByCity/%s?city=Cairo&country=Egypt&method=5" % day.strftime("%d-%m-%Y")
        t = json.load(urllib.request.urlopen(u, timeout=12))["data"]["timings"]
        r = {k: t[k][:5] for k in ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")}
        c = {ds: r}; wj(PRAYF, c); return r
    except Exception as e:
        log("تعذر جلب مواقيت الصلاة، استخدام تقريبية: " + repr(e)[:60])
        return {"Fajr": "05:00", "Dhuhr": "12:00", "Asr": "15:15", "Maghrib": "17:45", "Isha": "19:10"}

def _t(day, hhmm): h, m = map(int, hhmm.split(":")); return datetime.datetime.combine(day, datetime.time(h, m))

def build_plan(day=None):
    day = day or datetime.date.today(); c = cfg(); P = prayers(day); rnd = random.Random(day.toordinal() * 7 + 3)
    anch = {"fajr": P["Fajr"], "dhuhr": P["Dhuhr"], "asr": P["Asr"], "maghrib": P["Maghrib"], "isha": P["Isha"]}
    fri = day.weekday() == 4; slots = []
    for key, (typ, ref, off, desc) in SLOTS.items():
        if not c["on"].get(key, True): continue
        base = _t(day, anch.get(ref, ref)) + datetime.timedelta(minutes=off)
        if fri and key == "quote_2": base = _t(day, anch["dhuhr"]) - datetime.timedelta(minutes=70)   # قبل الجمعة
        if fri and key == "quran_morning": desc = "سورة الكهف (الجمعة)"
        base += datetime.timedelta(minutes=rnd.randint(-c["jitter"], c["jitter"]))
        slots.append({"key": key, "type": typ, "desc": desc, "at": base, "status": "pending", "note": ""})
    slots.sort(key=lambda s: s["at"])
    for i in range(1, len(slots)):          # فجوة دنيا بين أي منشورين
        gap = datetime.timedelta(minutes=c["min_gap"])
        if slots[i]["at"] - slots[i - 1]["at"] < gap: slots[i]["at"] = slots[i - 1]["at"] + gap
    for s in slots: s["t"] = s["at"].strftime("%H:%M"); del s["at"]
    return slots

def state():
    with LOCK:
        st = rj(STF, {}); today = datetime.date.today().isoformat()
        if st.get("date") != today:
            old = {s["key"]: s for s in st.get("slots", [])} if False else {}
            st = {"date": today, "slots": build_plan(), "qi": st.get("qi", 0), "ri": st.get("ri", 0)}
            wj(STF, st); log("تم بناء خطة اليوم: " + ", ".join("%s@%s" % (s["key"], s["t"]) for s in st["slots"]))
        return st
def save(st): wj(STF, st)

# ---- تنفيذ الأنواع ----
def api(path, body):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try: return 200, json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        try: return e.code, json.load(e)
        except Exception: return e.code, {}
    except Exception as e: return 0, {"error": repr(e)[:100]}

def adhkar_cat(kind):
    try:
        from autovideo.adhkar import library
        names = [(c["i"], c["n"]) for c in library.load()["cats"]]
    except Exception: return None
    keys = {"adhkar_morning": ("الصباح",), "adhkar_evening": ("المساء",), "adhkar_sleep": ("النوم",)}[kind]
    for i, n in names:
        if any(k in n for k in keys): return i
    return None

def run_slot(slot, c, st):
    typ, key, pl = slot["type"], slot["key"], c["plat"]
    if c["dry_run"]: return "ok", "تجربة فقط (لم يُنفَّذ)"
    if typ == "adhkar":
        cat = adhkar_cat(key)
        if cat is None: return "failed", "لم أجد تصنيف الأذكار المناسب"
        cmd = [sys.executable, "-u", "-m", "autovideo.adhkar.auto", "--test", str(cat)] + (["--fb"] if rj(os.path.join(BASE, "config.json"), {}).get("upload_facebook") else [])
        r = subprocess.run(cmd, cwd=BASE, capture_output=True, text=True, timeout=3000)
        return ("ok", "") if r.returncode == 0 else ("failed", (r.stderr or r.stdout)[-150:])
    if typ == "quote":
        from autovideo.quotes import lib as Q
        return Q.publish_quote_auto(pl["quote"])
    if typ in ("video", "short"):
        p = pl[typ]; body = {"mode": "auto", "topic": "", "scenes": 7 if typ == "video" else 6, "minutes": 3 if typ == "video" else 1,
                             "save_local": True, "upload_yt": "yt" in p, "upload_facebook": "fb" in p, "upload_tiktok": "tt" in p, "upload_instagram": "ig" in p}
        code, d = api("/api/start", body)
        if code == 409: return "retry", (d.get("msg") or "مشغول")
        if code == 200: BUSY["until"] = time.time() + (40 if typ == "video" else 15) * 60; return "ok", "بدأ التوليد"
        return "failed", str(d)[:120]
    if typ == "quran":
        for _ in range(3):
            fri_k = datetime.date.today().weekday() == 4 and key == "quran_morning"
            s, a, b = (18, 1, 10) if fri_k else QSEL[st.get("qi", 0) % len(QSEL)]; st["qi"] = st.get("qi", 0) + (0 if fri_k else 1)
            rec = QREC[st.get("ri", 0) % len(QREC)]; st["ri"] = st.get("ri", 0) + 1
            p = pl["quran"]
            code, d = api("/api/quran", {"surah": s, "from": a, "to": b, "reciter": rec, "save": True, "yt": "yt" in p, "fb": "fb" in p, "tt": "tt" in p, "ig": "ig" in p})
            if code == 409: return "retry", "مشغول"
            if code == 200: BUSY["until"] = time.time() + 12 * 60; return "ok", "سورة %d:%d-%d" % (s, a, b)
        return "failed", str(d)[:120]
    return "failed", "نوع غير معروف"

def tick():
    c = cfg()
    if not c["enabled"] or time.time() < BUSY["until"]: return
    st = state(); now = datetime.datetime.now(); win = datetime.timedelta(minutes=c["window"])
    for s in st["slots"]:
        if s["status"] != "pending": continue
        due = _t(now.date(), s["t"])
        if now < due: break
        if now > due + win: s["status"] = "missed"; s["note"] = "فات الموعد"; continue
        s["status"] = "running"; save(st)
        try: res, note = run_slot(s, c, st)
        except Exception as e: res, note = "failed", repr(e)[:150]
        if res == "retry": s["status"] = "pending"; s["note"] = note; save(st); BUSY["until"] = time.time() + 120
        else: s["status"] = {"ok": "done"}.get(res, res); s["note"] = str(note)[:160]; save(st)
        log("%s → %s %s" % (s["key"], s["status"], s["note"]))
        return

_TH = {"t": None}
def loop():
    while not STOP.wait(30):
        try: tick()
        except Exception as e: log("خطأ في المنسّق: " + repr(e)[:150])
def start():
    if _TH["t"] and _TH["t"].is_alive(): return
    STOP.clear(); _TH["t"] = threading.Thread(target=loop, daemon=True, name="smart"); _TH["t"].start(); log("المنسّق الذكي شغال")

# ---- واجهة الويب ----
PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>الجدولة الذكية</title>
<body dir=rtl style="font-family:sans-serif;background:#0b0f22;color:#fff;max-width:520px;margin:auto;padding:12px">
<h2>🧠 الجدولة الذكية</h2><div id=top></div><table id=t style="width:100%;border-collapse:collapse"></table>
<p><button onclick="post('/api/smart/rebuild')">🔄 إعادة بناء خطة اليوم</button> <button onclick="location.href='/'">⬅ الرئيسية</button></p>
<pre id=lg style="font-size:12px;white-space:pre-wrap;background:#182040;padding:8px;border-radius:8px"></pre>
<script>
function post(u,b){return fetch(u,{method:'POST',body:JSON.stringify(b||{})}).then(r=>r.json()).then(load)}
var IC={pending:'⏳',running:'🔵',done:'✅',failed:'❌',missed:'⚪'};
function load(){fetch('/api/smart/state').then(r=>r.json()).then(function(d){var c=d.cfg;
 document.getElementById('top').innerHTML='<label><input type=checkbox '+(c.enabled?'checked':'')+' onchange="post(\\'/api/smart/cfg\\',{enabled:this.checked})"> مفعّل</label> &nbsp; <label><input type=checkbox '+(c.dry_run?'checked':'')+' onchange="post(\\'/api/smart/cfg\\',{dry_run:this.checked})"> تجربة بدون نشر</label>';
 document.getElementById('t').innerHTML=d.slots.map(function(s){return '<tr style="border-bottom:1px solid #2a3a66"><td>'+s.t+'</td><td>'+s.desc+'</td><td>'+(IC[s.status]||'')+' <small>'+(s.note||'')+'</small></td><td><button onclick="post(\\'/api/smart/run\\',{key:\\''+s.key+'\\'})">▶</button></td></tr>'}).join('');
 document.getElementById('lg').textContent=d.log})}
load();setInterval(load,15000);
</script>"""

def handle(h, method):
    p = h.path.split("?")[0]
    try:
        if p == "/smart": return h.send_bytes(PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if p == "/api/smart/state":
            st = state(); lg = ""
            try: lg = "".join(open(LOGF, encoding="utf-8").readlines()[-12:])
            except Exception: pass
            return h.send_json({"cfg": cfg(), "slots": st["slots"], "log": lg})
        d = h.read_body() or {}
        if p == "/api/smart/cfg":
            u = rj(CFGF, {})
            for k in ("enabled", "dry_run", "jitter", "min_gap", "window", "on", "plat"):
                if k in d: u[k] = d[k]
            wj(CFGF, u); start(); return h.send_json({"ok": True})
        if p == "/api/smart/rebuild":
            st = state(); st["slots"] = build_plan(); save(st); return h.send_json({"ok": True})
        if p == "/api/smart/run":
            st = state(); s = next((x for x in st["slots"] if x["key"] == d.get("key")), None)
            if s: s["status"] = "pending"; s["t"] = (datetime.datetime.now() - datetime.timedelta(minutes=1)).strftime("%H:%M"); save(st); BUSY["until"] = 0
            return h.send_json({"ok": bool(s)})
        return h.send_json({"error": "unknown"}, 404)
    except Exception as e:
        return h.send_json({"error": repr(e)[:150]}, 500)

if __name__ == "__main__":
    if "--disable-old" in sys.argv:
        out = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
        open(os.path.join(BASE, "crontab.bak"), "w").write(out)
        keys = ("adhkar_auto", "quote_cron", "run_video", "quran")
        new = [("#OFF# " + l if any(k in l for k in keys) and not l.lstrip().startswith("#") else l) for l in out.splitlines()]
        subprocess.run(["crontab", "-"], input="\n".join(new) + "\n", text=True)
        print("تم تعطيل الجداول القديمة (نسخة احتياطية: crontab.bak)")
    else:
        for s in build_plan(): print(s["t"], s["key"], s["desc"])
