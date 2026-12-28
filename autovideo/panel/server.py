"""لوحة التحكم المحلية.

الواجهة بتتخدم زي ما هي: ui.html و adhkar_ui.html بيتقروا من مكان واحد
مضبوط في الثابت اللي تحت، ومفيش أي تعديل عليهم. المسارات بأسماء اللوحة
القديمة بالظبط عشان أزرار صفحته تشتغل من غير ما تتغير.

المسارات اللي لسه ما اتنقلتش بترجع 501 برسالة واضحة، مش رد مزيف.
"""
import http.server
import json
import os
import socketserver
import subprocess
import sys
import time
import urllib.parse

from autovideo import config, history, state
from autovideo.panel import events, jobs, runners, smart, stages, stats
from autovideo.panel import schedule as video_schedule
from autovideo.adhkar import bg as adhkar_bg
from autovideo.adhkar import library as adhkar_lib
from autovideo.quotes import lib as quote_lib
from autovideo.quran import schedule as quran_sched

HOST, PORT = "127.0.0.1", 8767   # نفس بورت اللوحة القديمة
ADHKAR_LOG = os.path.join(config.BASE, "adhkar_panel.log")
QUOTE_LOG = os.path.join(config.BASE, "quote_panel.log")
QURAN_LOG = os.path.join(config.BASE, "quran_panel.log")
QUOTE_SCHED_FILE = os.path.join(config.BASE, "quote_schedule.json")
MANUAL_URL = "http://127.0.0.1:8769"   # أداة التلاوة اليدوية على بورت 8769
ADHKAR_PROC, QUOTE_PROC, QURAN_PROC = {}, {}, {}
PLAT_KEYS = ["upload_youtube", "upload_instagram", "upload_facebook", "upload_tiktok"]
EXP_FILE = os.path.join(config.BASE, "key_expiry.json")
NET = {"mbps": None, "t": 0.0, "busy": False}


def _build_keys():
    """قائمة المفاتيح مع تاريخ الانتهاء اليدوي لو المستخدم كتبه."""
    try:
        from autovideo import keys_check
        r = keys_check.get_keys()
    except Exception as e:
        r = {"items": [], "checking": False, "error": str(e)[:80]}
    r.setdefault("items", [])
    exp = _read_json(EXP_FILE, {}) or {}
    today = time.time()
    for it in r.get("items") or []:
        manual = exp.get(it.get("name", ""))
        if manual:
            e = manual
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


def _net_measure():
    """قياس سرعة النت (نص ميجا من كلاودفلير). بيسجّل النتيجة في NET."""
    import urllib.request
    try:
        t0 = time.time()
        req = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=500000",
                                     headers={"User-Agent": "Mozilla/5.0"})
        d = urllib.request.urlopen(req, timeout=6).read()
        dt = max(time.time() - t0, 0.01)
        NET["mbps"] = round(len(d) * 8 / dt / 1e6, 1)
    except Exception:
        NET["mbps"] = None
    NET["t"] = time.time()
    NET["busy"] = False
    return NET["mbps"]


def _platforms(new=None):
    """منصات الإذكار: قراءة/كتابة في config.json بالأسماء القديمة.

    ده مش إعداد الفيديو: الفيديو بيقرا custom_settings.json (upload_yt...) عن
    طريق panel/jobs.py build_cfg، والإذكار والاقتباسات بيقروا config.json
    (upload_youtube...). عشان كده الكتابة هنا في config.json مقصودة.
    """
    path = os.path.join(config.BASE, "config.json")
    c = _read_json(path, {})
    if new:
        for k in PLAT_KEYS:
            if k in new:
                c[k] = bool(new[k])
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    return {k: bool(c.get(k)) for k in PLAT_KEYS}
LOG_FILE = os.path.join(config.BASE, "panel.log")

# المكان الوحيد اللي بيتحدد فيه ملفات الواجهة.
UI_HTML = os.path.join(config.BASE, "ui.html")
ADHKAR_UI_HTML = os.path.join(config.BASE, "adhkar_ui.html")
QUOTE_POPUP_HTML = os.path.join(config.BASE, "quote_popup.html")

NOT_PORTED = "المسار ده لسه ما اتنقلش للنسخة الجديدة"

# مسارات اللوحة القديمة اللي لسه ما اتنقلتش. بترجع 501 صريحة بدل رد مزيف.
# كل مسارات اللوحة القديمة. اللي لسه ما اتنقلش بيرجع 501 صريح.
OLD_GET = {
    "/", "/adhkar", "/events", "/feed.xml", "/sw.js", "/smart", "/stats",
    "/quran-manual", "/upload-errors", "/api/status", "/api/stages", "/api/net",
    "/api/history", "/api/log", "/api/schedule", "/api/sched_get", "/api/qsched_get",
    "/api/quote_sched_get", "/api/adhkar_get", "/api/adhkar_items",
    "/api/adhkar_audio", "/api/adhkar_job", "/api/adhkar_platforms",
    "/api/adhkar_preview", "/api/adhkar_scheduler_status", "/api/quran_reciters",
    "/api/quran_preview_audio", "/api/quran_status", "/api/keys",
    "/api/key_refresh", "/api/problems", "/api/upload_status", "/api/tests",
}
OLD_POST = {
    "/api/start", "/api/redo", "/api/stop", "/api/retry_upload", "/api/key_expiry",
    "/api/sched_set", "/api/qsched_set", "/api/quote_sched_set", "/api/quote",
    "/api/quran", "/api/quran_preview", "/api/quran_stop", "/api/adhkar_set",
    "/api/adhkar_generate", "/api/adhkar_platforms", "/api/adhkar_scheduler_start",
    "/api/adhkar_scheduler_stop", "/api/notify",
}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _read_text(path):
    with open(path, "rb") as f:
        return f.read()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "autovideo-panel"

    def log_message(self, *a):
        pass

    # ─── أدوات الرد ──────────────────────────────────────────────────────────
    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        return obj

    def send_bytes(self, data, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
        return data

    def read_body(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n).decode("utf-8") or "{}"
            return json.loads(raw)
        except Exception:
            return None

    def query(self):
        return urllib.parse.parse_qs(self.path.partition("?")[2])

    # ─── المسارات ────────────────────────────────────────────────────────────
    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/quran-manual" or path.startswith("/quran-manual/"):
                return self.proxy_manual()
            if path == "/smart" or path.startswith("/api/smart/"):
                return smart.handle(self, "GET")
            if path == "/stats" or path.startswith("/api/st/"):
                return stats.handle(self, "GET")
            if path.startswith("/api/ab/"):
                return adhkar_bg.handle(self, "GET")
            if path.startswith("/api/qb/"):
                return quote_lib.handle(self, "GET")
            handler = self._GET.get(path)
            if handler:
                return handler(self)
            if path in NOT_PORTED_GET:
                return self._todo()
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": repr(e)[:200]}, 500)

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            if path == "/quran-manual" or path.startswith("/quran-manual/"):
                return self.proxy_manual()
            if path == "/smart" or path.startswith("/api/smart/"):
                return smart.handle(self, "POST")
            if path == "/stats" or path.startswith("/api/st/"):
                return stats.handle(self, "POST")
            if path.startswith("/api/ab/"):
                return adhkar_bg.handle(self, "POST")
            if path.startswith("/api/qb/"):
                return quote_lib.handle(self, "POST")
            handler = self._POST.get(path)
            if handler:
                return handler(self)
            if path in NOT_PORTED_POST:
                return self._todo()
            return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": repr(e)[:200]}, 500)

    # ─── صفحات ───────────────────────────────────────────────────────────────
    def page_index(self):
        return self.send_bytes(_read_text(UI_HTML), "text/html; charset=utf-8")

    def page_adhkar(self):
        return self.send_bytes(_read_text(ADHKAR_UI_HTML), "text/html; charset=utf-8")

    # ─── حالة ومعلومات ───────────────────────────────────────────────────────
    def api_status(self):
        status = {"result": "idle", "stage": "", "percent": 0, "title": ""}
        job = (state.load() or {}).get("job") or {}
        if job:
            status["title"] = job.get("title", "")
            if job.get("uploaded"):
                status.update(result="done", stage="تم", percent=100)
            elif job.get("final"):
                status.update(result="running", stage="جاري الرفع أو الحفظ", percent=90)
            else:
                status.update(result="running", stage="جاري التوليد", percent=50)
        return self.send_json(status)

    def api_history(self):
        try:
            items = [dict(r) for r in reversed(history.load())]
        except Exception:
            items = []
        for r in items:
            r.pop("job", None)
        return self.send_json({"items": items})

    def api_log(self):
        try:
            with open(LOG_FILE, "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 4000))
                data = f.read()
        except Exception:
            data = b"No logs yet."
        return self.send_bytes(data, "text/plain; charset=utf-8")

    def api_sched_get(self):
        return self.send_json(video_schedule.get_sched())

    def api_schedule(self):
        return self.send_json(video_schedule.describe(video_schedule.get_sched()))

    def api_qsched_get(self):
        return self.send_json(_read_json(quran_sched.CFG, {}))

    def api_quote_sched_get(self):
        return self.send_json(_read_json(os.path.join(config.BASE, "quote_schedule.json"), {}))

    def api_adhkar_audio(self):
        cat = self.query().get("cat", [""])[0]
        data = adhkar_lib.audio_bytes(cat)
        if not data:
            return self.send_json({"error": "مفيش تسجيل للتصنيف ده"}, 404)
        return self.send_bytes(data, "audio/mpeg")

    # ─── إعدادات ─────────────────────────────────────────────────────────────
    def api_sched_set(self):
        d = self.read_body()
        try:
            video_schedule.set_sched(d or {})
        except ValueError:
            return self.send_json({"error": "قيم غير صحيحة"}, 400)
        except Exception as e:
            return self.send_json({"error": "تعذر تحديث الجدولة: " + str(e)[:60]}, 500)
        return self.send_json({"ok": True})

    def api_qsched_set(self):
        d = self.read_body() or {}
        quran_sched.save(d)
        return self.send_json({"ok": True})

    def api_adhkar_set(self):
        return self.send_json(adhkar_lib.handle("/api/adhkar_set", self.read_body()))

    def api_adhkar_get(self):
        try:
            return self.send_json(adhkar_lib.handle("/api/adhkar_get"))
        except Exception as e:
            return self.send_json({"error": "تعذر قراءة ملف الأذكار: " + str(e)[:120],
                                   "sched": adhkar_lib.DEFAULT_SCHED, "cats": []}, 503)

    def api_adhkar_items(self):
        cat = self.query().get("cat", [None])[0]
        try:
            return self.send_json(adhkar_lib.items(cat))
        except Exception as e:
            return self.send_json({"items": [],
                                   "error": "تعذر قراءة ملف الأذكار: " + str(e)[:120]}, 503)

    def api_notify(self):
        d = self.read_body() or {}
        from autovideo import notify
        msg = str(d.get("msg") or d.get("content") or "")[:300]
        notify.notify(d.get("title") or "AutoVideo", msg, level="error")
        return self.send_json({"ok": True})

    # ─── توليد الأذكار والحكم والقرآن ────────────────────────────────────────
    def _spawn(self, args, log_path, holder, **meta):
        p = holder.get("p")
        if p is not None and p.poll() is None:
            return False
        with open(log_path, "w", encoding="utf-8") as log:
            holder["p"] = subprocess.Popen([sys.executable, "-u"] + args,
                                           cwd=config.BASE, stdout=log,
                                           stderr=subprocess.STDOUT)
        holder.update(meta)
        holder["started"] = time.time()
        return True

    def api_adhkar_generate(self):
        data = self.read_body() or {}
        try:
            cat = int(data.get("cat"))
            dhikr = int(data.get("dhikr"))
            if not any(x["id"] == dhikr for x in adhkar_lib.items(cat)["items"]):
                raise ValueError("الذكر غير موجود في التصنيف")
        except Exception as e:
            return self.send_json({"error": "بيانات التوليد غير صالحة: " + str(e)[:120]}, 400)
        platforms = ",".join(k for k in ("yt", "fb", "ig", "tt")
                             if k in (data.get("platforms") or []))
        ok = self._spawn(["-m", "autovideo.adhkar.manual", "--cat", str(cat),
                          "--dhikr", str(dhikr), "--platforms", platforms],
                         ADHKAR_LOG, ADHKAR_PROC, cat=cat, dhikr=dhikr)
        if not ok:
            return self.send_json({"error": "يوجد فيديو أذكار قيد التوليد بالفعل"}, 409)
        return self.send_json({"ok": True})

    def api_quote(self):
        if not self._spawn(["-m", "autovideo.quotes.auto"], QUOTE_LOG, QUOTE_PROC):
            return self.send_json({"error": "عملية توليد الحكم شغالة بالفعل"}, 409)
        return self.send_json({"ok": True, "msg": "بدأ توليد الحكمة"})

    def api_quran(self):
        data = self.read_body() or {}
        try:
            s = int(data["surah"])
            a = int(data["from"])
            b = int(data["to"])
            rec = data["reciter"]
            if not (1 <= s <= 114 and 1 <= a <= b and b - a < 15):
                raise ValueError("نطاق الآيات غير صالح")
            from autovideo.quran import mp3quran
            mp3quran.validate_range(rec, s, a, b)
        except Exception as e:
            return self.send_json({"error": "بيانات أو توقيتات غير صالحة: " + str(e)[:120]}, 400)
        if data.get("save") is False and not (data.get("fb") or data.get("yt")
                                              or data.get("tt") or data.get("ig")):
            return self.send_json({"error": "فعّل حفظ على الجهاز أو اختر منصة نشر"}, 400)
        args = ["-m", "autovideo.quran.video", str(s), str(a), str(b), rec]
        args += ["--" + k for k in ("fb", "yt", "tt", "ig") if data.get(k)]
        if data.get("save") is False:
            args.append("--nosave")
        if not self._spawn(args, QURAN_LOG, QURAN_PROC):
            return self.send_json({"error": "فيه فيديو قرآن شغال بالفعل"}, 409)
        return self.send_json({"ok": True})

    def api_adhkar_scheduler_start(self):
        ok, message = runners.start()
        return self.send_json({"ok": ok, "message": message, "scheduler": runners.status()},
                              200 if ok else 409)

    def api_adhkar_scheduler_stop(self):
        st = runners.stop()
        return self.send_json({"ok": True,
                               "message": "تم إيقاف الجدولة؛ قد ينتهي الفيديو الجاري فقط",
                               "scheduler": st})

    def api_adhkar_scheduler_status(self):
        return self.send_json(runners.status())

    def api_quote_sched_set(self):
        data = self.read_body() or {}
        try:
            days = {}
            for d in range(7):
                e = (data.get("days") or {}).get(str(d)) or {}
                h, m = int(e.get("h", 10)), int(e.get("m", 0))
                if not (0 <= h <= 23 and 0 <= m <= 59):
                    raise ValueError
                days[str(d)] = {"on": bool(e.get("on")), "h": h, "m": m}
        except Exception:
            return self.send_json({"error": "قيم غير صحيحة"}, 400)
        cfg = {"days": days}
        jobs.write_json(QUOTE_SCHED_FILE, cfg)
        try:
            out = subprocess.run(["crontab", "-l"], capture_output=True, text=True,
                                 timeout=5).stdout or ""
            keep = [l for l in out.splitlines() if l.strip() and "quote_cron.sh" not in l]
            for d in range(7):
                e = days[str(d)]
                if e["on"]:
                    keep.append("%d %d * * %d %s/quote_cron.sh"
                                % (e["m"], e["h"], d, config.BASE))
            subprocess.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True,
                           timeout=10, check=True)
        except Exception as e:
            return self.send_json({"error": "تعذر تحديث الجدولة: " + str(e)[:60]}, 500)
        return self.send_json({"ok": True})

    # ─── تشغيل وإيقاف ────────────────────────────────────────────────────────
    def _start(self, path):
        data = self.read_body()
        if data is None:
            return self.send_json({"error": "bad request"}, 400)
        with jobs.START_LOCK:
            if jobs.busy():
                return self.send_json({"error": "busy",
                                       "msg": "فيه فيديو شغال بالفعل؛ انتظر انتهاءه "
                                              "أو استخدم زر إيقاف"}, 409)
            if jobs.incomplete_job():
                return self.send_json({"error": "incomplete_job",
                                       "msg": "هناك مهمة سابقة غير مكتملة؛ أكملها أو "
                                              "استخدم زر إيقاف لمسح حالتها قبل بدء مهمة جديدة"}, 409)
            cfg = jobs.build_cfg(data, path)
            if cfg is None:
                return self.send_json({"error": "not found",
                                       "msg": "الفيديو غير موجود في السجل"}, 404)
            jobs.start_job(cfg)
        return self.send_json({"status": "started"})

    def api_start(self):
        return self._start("/api/start")

    def api_redo(self):
        return self._start("/api/redo")

    def api_stop(self):
        qp = QURAN_PROC.get("p")
        if qp is not None and qp.poll() is None and not jobs.is_running():
            jobs.kill(qp)
        jobs.kill_process()
        try:
            with open(jobs.LOG_FILE, "a", encoding="utf-8") as f:
                f.write("\n--- STOPPED ---\n")
        except Exception:
            pass
        jobs.reset_state()
        return self.send_json({"status": "stopped"})

    def api_retry_upload(self):
        from autovideo.publish import orchestrator
        data = self.read_body() or {}
        platform = str(data.get("platform") or "").strip()
        if platform not in ("youtube", "facebook", "tiktok", "instagram"):
            return self.send_json({"error": "platform غير صالح"}, 400)
        st = state.load() or {}
        job = st.get("job") or {}
        final = jobs.resolve_final_path(job, st)
        if not job or not final:
            return self.send_json({"error": "الفيديو الأصلي مش موجود"}, 400)

        def save_cb(s):
            jobs.write_json(state.STATE_FILE, s)

        try:
            from autovideo.upload_log import log_upload_error
            ok = jobs.retry_upload(platform, job, final, orchestrator.upload_one,
                                   save_cb, log_upload_error)
            st = state.load() or st
            st["job"] = job
            jobs.write_json(state.STATE_FILE, st)
            return self.send_json({"ok": bool(ok), "platform": platform})
        except Exception as e:
            return self.send_json({"error": str(e)[:300]}, 500)

    # ─── أداة القص اليدوي (بروكسي) ───────────────────────────────────────────
    def proxy_manual(self):
        """يمرر الطلب لأداة التلاوة اللي على بورت 8769 ويصلّح مسارات الرد."""
        import urllib.error
        import urllib.request

        target = MANUAL_URL + self.path[len("/quran-manual"):]
        body = None
        headers = {}
        if self.command == "POST":
            n = min(int(self.headers.get("Content-Length", "0")), 1000000)
            body = self.rfile.read(n)
            headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
        req = urllib.request.Request(target, data=body, headers=headers, method=self.command)
        try:
            resp = urllib.request.urlopen(req, timeout=60)
            code = resp.status
            ctype = resp.headers.get("Content-Type", "application/octet-stream")
            data = resp.read()
            resp.close()
        except urllib.error.HTTPError as e:
            code = e.code
            ctype = e.headers.get("Content-Type", "application/json")
            data = e.read()
            e.close()
        except Exception as e:
            return self.send_json({"error": "تعذر الاتصال بأداة القص: " + str(e)[:160]}, 502)

        for src, dst in ((b'"/api/', b'"/quran-manual/api/'),
                         (b'"/media/', b'"/quran-manual/media/'),
                         (b'"/edited/', b'"/quran-manual/edited/')):
            data = data.replace(src, dst)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


    def send_audio(self, data):
        """يرسل صوت ويدعم Range عشان المتصفح يقدر يقدّم ويأخّر."""
        size, start, end, code = len(data), 0, len(data) - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            try:
                a, b = rng[6:].split(",")[0].split("-")
                if a:
                    start = int(a)
                    if b:
                        end = min(int(b), size - 1)
                elif b:
                    start = max(0, size - int(b))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.end_headers()
                    return None
                code = 206
            except Exception:
                start, end, code = 0, size - 1, 200
        chunk = data[start:end + 1]
        self.send_response(code)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(chunk)))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        self.wfile.write(chunk)
        return chunk

    # ─── معاينة ذكر ──────────────────────────────────────────────────────────
    def api_adhkar_preview(self):
        q = self.query()
        out = os.path.join(config.BASE, "adhkar_preview.png")
        try:
            subprocess.run([sys.executable, "-u", "-m", "autovideo.adhkar.manual",
                            "--cat", str(int(q["cat"][0])),
                            "--dhikr", str(int(q["dhikr"][0])), "--preview", out],
                           cwd=config.BASE, check=True, capture_output=True, timeout=90)
            with open(out, "rb") as f:
                return self.send_bytes(f.read(), "image/png")
        except Exception as e:
            err = getattr(e, "stderr", None)
            msg = err.decode("utf-8", "replace")[-300:] if err else str(e)[:200]
            return self.send_json({"error": msg}, 400)

    # ─── أحداث ───────────────────────────────────────────────────────────────
    def page_events(self):
        return self.send_bytes(events.events_html().encode("utf-8"),
                               "text/html; charset=utf-8")

    def page_feed(self):
        return self.send_bytes(events.events_atom().encode("utf-8"),
                               "application/atom+xml; charset=utf-8")

    def page_sw(self):
        return self.send_bytes(events.SW_JS.encode("utf-8"), "application/javascript")

    # ─── المفاتيح ────────────────────────────────────────────────────────────
    def api_keys(self):
        return self.send_json(_build_keys())

    def api_key_expiry(self):
        data = self.read_body() or {}
        name = str(data.get("name") or "")[:120]
        date = str(data.get("date") or "").strip()
        if not name:
            return self.send_json({"error": "bad request"}, 400)
        exp = _read_json(EXP_FILE, {}) or {}
        if date:
            try:
                time.strptime(date, "%Y-%m-%d")
            except ValueError:
                return self.send_json({"error": "bad date",
                                       "msg": "اكتب التاريخ بصيغة 2026-12-31"}, 400)
            exp[name] = date
        else:
            exp.pop(name, None)
        jobs.write_json(EXP_FILE, exp)
        return self.send_json({"status": "ok"})

    def api_key_refresh(self):
        try:
            from autovideo import keys_check
            result = keys_check.refresh_now()
            if result.get("error"):
                return self.send_json({"ok": False, "error": result["error"]}, 502)
            return self.send_json({"ok": True})
        except Exception as e:
            return self.send_json({"ok": False, "error": "فشل فحص المفاتيح",
                                   "msg": str(e)[:160]}, 500)

    # ─── المراحل والمشاكل ────────────────────────────────────────────────────
    def api_stages(self):
        rc = jobs.process.poll() if jobs.process is not None else None
        return self.send_json(stages.get_stages(jobs.LOG_FILE, jobs.CUSTOM_FILE,
                                                jobs.is_running(), rc))

    def api_problems(self):
        text = (stages.read_tail(jobs.LOG_FILE, 300000) + "\n"
                + stages.read_tail(ADHKAR_LOG, 100000) + "\n"
                + stages.read_tail(QURAN_LOG, 100000))
        return self.send_json({"items": stages.scan_problems(text, 40),
                               "time": time.strftime("%H:%M:%S")})

    # ─── شبكة وحالة تشغيل ────────────────────────────────────────────────────
    def api_net(self):
        import threading as _t

        stale = time.time() - NET["t"] > 8
        if stale and not NET["busy"]:
            if NET["t"] == 0.0 and NET["mbps"] is None:
                # أول نداء: نقيس هنا ونستنى، عشان الكارت ما يبدأش بشرطات.
                _net_measure()
            else:
                NET["busy"] = True
                _t.Thread(target=_net_measure, daemon=True).start()
        return self.send_json({"mbps": NET["mbps"]})

    def api_adhkar_job(self):
        p = ADHKAR_PROC.get("p")
        rc = p.poll() if p is not None else None
        running = p is not None and rc is None
        started = float(ADHKAR_PROC.get("started") or 0)
        try:
            with open(ADHKAR_LOG, encoding="utf-8", errors="replace") as f:
                job_log = f.read()[-8000:]
        except Exception:
            job_log = ""
        return self.send_json({
            "running": running,
            "result": "running" if running else ("done" if rc == 0 else
                                                 ("error" if rc is not None else "idle")),
            "cat": ADHKAR_PROC.get("cat"),
            "dhikr": ADHKAR_PROC.get("dhikr"),
            "platforms": [],
            "started": started,
            "elapsed": int(max(0, time.time() - started)) if started else 0,
            "exit_code": rc,
            "log": job_log,
        })

    # ─── منصات الأذكار ───────────────────────────────────────────────────────
    def api_adhkar_platforms(self):
        return self.send_json(_platforms())

    def api_adhkar_platforms_set(self):
        new = self.read_body() or {}
        return self.send_json(_platforms(new))

    # ─── قرآن ────────────────────────────────────────────────────────────────
    def api_quran_reciters(self):
        from autovideo.quran import mp3quran
        try:
            return self.send_json({"recordings": mp3quran.recordings()})
        except Exception as e:
            return self.send_json({"error": "تعذر تحميل تسجيلات MP3Quran: "
                                            + str(e)[:120]}, 503)

    def api_quran_preview_audio(self):
        from autovideo.quran import mp3quran
        try:
            name = self.query().get("file", [""])[0]
            if (not name.startswith("mp3quran_preview_read") or not name.endswith(".mp3")
                    or os.path.basename(name) != name):
                return self.send_json({"error": "اسم ملف غير صالح"}, 400)
            root = os.path.realpath(mp3quran.WORK)
            target = os.path.realpath(os.path.join(root, name))
            if os.path.commonpath([root, target]) != root or not os.path.isfile(target):
                return self.send_json({"error": "ملف المعاينة غير موجود"}, 404)
            with open(target, "rb") as f:
                return self.send_audio(f.read())
        except Exception as e:
            return self.send_json({"error": "تعذر قراءة المعاينة: " + str(e)[:100]}, 400)

    def api_quran_status(self):
        p = QURAN_PROC.get("p")
        run = p is not None and p.poll() is None
        try:
            with open(QURAN_LOG, encoding="utf-8", errors="ignore") as f:
                tail = f.read().strip().splitlines()[-3:]
        except Exception:
            tail = []
        return self.send_json({"running": run,
                               "log": " | ".join(x[:150] for x in tail)})

    def api_quran_preview(self):
        from autovideo.quran import mp3quran
        data = self.read_body() or {}
        try:
            s = int(data["surah"])
            a = int(data["from"])
            b = int(data["to"])
            rec = data["reciter"]
            path = mp3quran.clip_range(rec, s, a, b)
            return self.send_json({"ok": True,
                                   "url": "/api/quran_preview_audio?file="
                                          + os.path.basename(path)})
        except Exception as e:
            return self.send_json({"error": "تعذر تجهيز المعاينة: " + str(e)[:140]}, 400)

    def api_quran_stop(self):
        p = QURAN_PROC.get("p")
        if p is not None and p.poll() is None:
            jobs.kill(p)
            try:
                with open(QURAN_LOG, "a", encoding="utf-8") as f:
                    f.write("\n--- STOPPED ---\n")
            except Exception:
                pass
        return self.send_json({"ok": True})

    # ─── رفع وأخطاء ──────────────────────────────────────────────────────────
    def api_upload_status(self):
        st = state.load() or {}
        job = st.get("job") or {}
        final = jobs.resolve_final_path(job, st)
        return self.send_json({
            "has_job": bool(job),
            "title": job.get("title", ""),
            "final_exists": bool(final),
            "final_path": final,
            "platforms": {
                "youtube": {"done": bool(job.get("video_id")),
                            "uncertain": bool(job.get("yt_upload_uncertain"))},
                "facebook": {"done": bool(job.get("fb_video_id")),
                             "uncertain": bool(job.get("fb_upload_uncertain"))},
                "tiktok": {
                    # done = تسليم إلى Inbox اكتمل، وليس بالضرورة نشرًا عامًا.
                    "done": bool(job.get("tiktok_done")),
                    "status": ("published" if job.get("tiktok_id") else
                               "draft_pending_app_approval" if job.get("tiktok_draft_id") else
                               "uncertain" if job.get("tiktok_upload_uncertain") else "not_sent"),
                    "draft_id": job.get("tiktok_draft_id"),
                    "public_id": job.get("tiktok_id"),
                    "uncertain": bool(job.get("tiktok_upload_uncertain")),
                },
                "instagram": {"done": bool(job.get("ig_media_id")),
                              "uncertain": bool(job.get("ig_publish_uncertain"))},
            },
        })

    def page_upload_errors(self):
        import html
        from autovideo.upload_log import tail_errors
        rows = ""
        for e in reversed(tail_errors(100)):
            rows += ('<div style="border:1px solid #444;border-radius:8px;padding:10px;'
                     'margin:8px 0;background:#1a1a1a;color:#ddd;font-family:monospace;'
                     'font-size:13px">'
                     '<div><b>%s</b> — %s — HTTP %s</div>'
                     '<div style="color:#f88">%s</div>'
                     '<div style="color:#aaa;font-size:11px;margin-top:4px">%s</div></div>') % (
                html.escape(str(e.get("platform", "?"))),
                html.escape(str(e.get("ts", ""))),
                html.escape(str(e.get("http_code", "-"))),
                html.escape((e.get("reason") or "")[:200]),
                html.escape((e.get("body") or "")[:300]))
        page = ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>أخطاء الرفع</title></head>'
                '<body style="font-family:sans-serif;padding:12px;background:#0e0e0e">'
                '<h2 style="color:#fff">🔍 أخطاء الرفع (آخر 100)</h2>'
                '<a href="/" style="color:#4f8cff;text-decoration:none">← رجوع للرئيسية</a>'
                '<div style="margin-top:16px">'
                + (rows or '<p style="color:#888">لا توجد أخطاء مسجلة.</p>')
                + '</div></body></html>')
        return self.send_bytes(page.encode("utf-8"), "text/html; charset=utf-8")

    def api_tests(self):
        try:
            out = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                                 cwd=config.BASE, capture_output=True, text=True, timeout=240)
            return self.send_json({"ok": out.returncode == 0, "rc": out.returncode,
                                   "stdout": out.stdout[-12000:],
                                   "stderr": out.stderr[-2000:]})
        except subprocess.TimeoutExpired:
            return self.send_json({"ok": False, "error": "timeout 240s"}, 504)
        except Exception as e:
            return self.send_json({"ok": False, "error": str(e)[:200]}, 500)

    # ─── مسارات لسه ──────────────────────────────────────────────────────────
    def _todo(self):
        return self.send_json({"error": NOT_PORTED, "path": self.path.split("?")[0]}, 501)

    _GET = {
        "/": page_index,
        "/adhkar": page_adhkar,
        "/api/status": api_status,
        "/api/history": api_history,
        "/api/log": api_log,
        "/api/sched_get": api_sched_get,
        "/api/schedule": api_schedule,
        "/api/qsched_get": api_qsched_get,
        "/api/quote_sched_get": api_quote_sched_get,
        "/api/adhkar_audio": api_adhkar_audio,
        "/api/adhkar_get": api_adhkar_get,
        "/api/adhkar_items": api_adhkar_items,
        "/api/adhkar_scheduler_status": api_adhkar_scheduler_status,
        "/api/adhkar_job": api_adhkar_job,
        "/api/adhkar_platforms": api_adhkar_platforms,
        "/api/quran_reciters": api_quran_reciters,
        "/api/quran_preview_audio": api_quran_preview_audio,
        "/api/quran_status": api_quran_status,
        "/api/net": api_net,
        "/api/stages": api_stages,
        "/api/keys": api_keys,
        "/api/key_refresh": api_key_refresh,
        "/api/problems": api_problems,
        "/api/upload_status": api_upload_status,
        "/upload-errors": page_upload_errors,
        "/events": page_events,
        "/feed.xml": page_feed,
        "/sw.js": page_sw,
        "/api/tests": api_tests,
        "/api/adhkar_preview": api_adhkar_preview,
    }
    _POST = {
        "/api/start": api_start,
        "/api/redo": api_redo,
        "/api/stop": api_stop,
        "/api/retry_upload": api_retry_upload,
        "/api/adhkar_set": api_adhkar_set,
        "/api/sched_set": api_sched_set,
        "/api/qsched_set": api_qsched_set,
        "/api/quote_sched_set": api_quote_sched_set,
        "/api/adhkar_scheduler_start": api_adhkar_scheduler_start,
        "/api/adhkar_scheduler_stop": api_adhkar_scheduler_stop,
        "/api/adhkar_platforms": api_adhkar_platforms_set,
        "/api/quran_preview": api_quran_preview,
        "/api/quran_stop": api_quran_stop,
        "/api/key_expiry": api_key_expiry,
        "/api/notify": api_notify,
        "/api/adhkar_generate": api_adhkar_generate,
        "/api/quote": api_quote,
        "/api/quran": api_quran,
        "/api/quote_sched_set": api_quote_sched_set,
        "/api/adhkar_scheduler_start": api_adhkar_scheduler_start,
        "/api/adhkar_scheduler_stop": api_adhkar_scheduler_stop,
        "/api/adhkar_platforms": api_adhkar_platforms_set,
        "/api/quran_preview": api_quran_preview,
        "/api/quran_stop": api_quran_stop,
    }


NOT_PORTED_GET = OLD_GET - set(Handler._GET) - {"/smart", "/stats", "/quran-manual"}
NOT_PORTED_POST = OLD_POST - set(Handler._POST)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


def serve(host=HOST, port=PORT, background=True):
    """يشغّل اللوحة، ومعاها المنسّق الذكي والإحصائيات زي القديم."""
    if background:
        try:
            smart.start()
        except Exception as e:
            print("smart scheduler did not start:", repr(e)[:120], flush=True)
        try:
            stats.start()
        except Exception as e:
            print("stats collector did not start:", repr(e)[:120], flush=True)
    print("🚀 اللوحة شغالة على: http://%s:%d" % (host, port), flush=True)
    return Server((host, port), Handler).serve_forever()


if __name__ == "__main__":
    serve()
