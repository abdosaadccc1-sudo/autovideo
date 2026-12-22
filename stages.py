import json
import re
import time

AR = {"الصورة": "image", "الصوت": "audio", "المقطع": "clip"}

NAMES = {
    "health": "فحص النظام والمساحة",
    "new_job": "كتابة السيناريو ومراجعة الحقائق",
    "concat": "دمج المشاهد والموسيقى",
    "upload": "رفع الفيديو (يوتيوب / فيسبوك)",
    "tiktok": "نسخة تيك توك العمودية ورفعها",
}
KINDS = {
    "image": "توليد صورة المشهد",
    "audio": "تسجيل صوت المشهد",
    "clip": "تركيب مقطع المشهد",
}
WEIGHT = {"health": 1, "new_job": 8, "image": 3, "audio": 1.5, "clip": 3,
          "concat": 5, "upload": 6, "tiktok": 5}

# (نمط, رسالة بالعربي, الحل المقترح, الخطورة)
RULES = [
    ("^FB failed|^FB: [45]\\d\\d", "فشل نشر فيديو القرآن على فيسبوك", "راجع توكن الصفحة fb_page_token", "err"),
    ("^YT failed|^YT: [45]\\d\\d", "فشل نشر فيديو القرآن على يوتيوب", "راجع ربط الحساب أو الحصة اليومية", "err"),
    ("^TT failed|^TT: [1-9]", "فشل رفع فيديو القرآن على تيك توك", "راجع التوكن أو المسودات المعلّقة", "err"),
    ("^FAILED:", "فشل كل رفع فيديو القرآن (الفيديو محفوظ)", "ارفعه يدوياً من مجلد Movies", "err"),
    ("فيه فيديو قرآن تاني شغال", "فيه فيديو قرآن شغال بالفعل", "انتظر لحد ما يخلص أو اضغط إيقاف", "warn"),
    ("spam_risk_too_many_pending_share", "تيك توك رافض: عندك فيديوهات معلّقة", "انشر أو امسح المسودات من تطبيق تيك توك ثم أعد المحاولة", "err"),
    ("access_token_invalid|invalid_access_token", "توكن تيك توك انتهى", "شغّل get_token.py لتجديد التوكن", "err"),
    ("scope_not_authorized", "صلاحية تيك توك ناقصة في التطبيق", "فعّل صلاحية رفع الفيديو في لوحة مطوري تيك توك", "err"),
    ("unaudited_client", "تطبيق تيك توك غير معتمد: النشر خاص فقط", "اطلب اعتماد التطبيق من تيك توك أو انشر يدوياً", "warn"),
    ("OAuthException|Error validating access token", "توكن فيسبوك انتهى أو غير صالح", "ولّد توكن صفحة جديد وحدّثه في config.json", "err"),
    ("فشل رفع الفيديو على فيسبوك|facebook upload failed", "فشل رفع الفيديو على فيسبوك", "راجع fb_page_id و fb_page_token، وتأكد من حجم الفيديو", "err"),
    ("فشل رفع تيك توك|tiktok upload failed", "فشل رفع تيك توك (الفيديو محفوظ على الجهاز)", "ارفعه يدوياً من مجلد Movies أو أعد المحاولة لاحقاً", "err"),
    ("فشل تجهيز نسخة تيك توك", "تعذر تجهيز النسخة العمودية لتيك توك", "تأكد من ffmpeg ومن المساحة الفارغة", "err"),
    ("quotaExceeded|uploadLimitExceeded|YouTube quota", "حصة يوتيوب اليومية خلصت", "السكربت هيكمل في التشغيل القادم، التقدم محفوظ", "warn"),
    ("invalid_grant", "انتهت صلاحية ربط حساب يوتيوب", "جدّد yt_refresh_token من جديد", "err"),
    (r"\b503\b", "خدمة Gemini أو الصور مزدحمة الآن", "السكربت بينتظر ويعيد المحاولة تلقائياً", "warn"),
    (r"\b429\b", "تم تجاوز حد الطلبات", "السكربت بينتظر ويعيد المحاولة تلقائياً", "warn"),
    ("Image limit|Image scene \\d+ attempt", "توليد الصورة بيتعثر، بيعيد المحاولة", "لو استمر، هيستخدم صورة المشهد السابق", "warn"),
    ("Script response malformed", "رد السيناريو من Gemini غير سليم", "السكربت بيعيد طلب السيناريو", "warn"),
    ("Topic already used", "الموضوع متكرر، بيطلب موضوعاً آخر", "لا حاجة لأي إجراء", "info"),
    ("Subtitles failed", "فشلت الترجمة على أحد المشاهد، كمّل بدونها", "لا حاجة لأي إجراء", "warn"),
    ("Music failed", "فشل إضافة الموسيقى، الفيديو بدونها", "تأكد من ملف music.mp3", "warn"),
    ("Local save failed", "تعذر حفظ نسخة على الجهاز", "نفّذ termux-setup-storage وتأكد من المساحة", "warn"),
    ("History save failed", "تعذر حفظ الفيديو في سجل الفيديوهات", "تأكد من المساحة وصلاحية الكتابة", "warn"),
    ("صوت التعليق ضايع", "صوت التعليق ضاع في بعض المشاهد", "أعد تشغيل الفيديو", "err"),
    ("final video missing or too small|failed decode check|shorter than scenes", "الفيديو النهائي تالف أو ناقص", "أعد التشغيل، التقدم محفوظ", "err"),
    ("Another run is active", "فيه تشغيل آخر شغال بالفعل", "انتظر لحد ما يخلص أو اضغط إيقاف", "warn"),
    ("state.json corrupt", "ملف الحالة كان تالفاً وتم إصلاحه", "لا حاجة لأي إجراء", "warn"),
    ("low disk space|No space left", "مساحة التخزين ممتلئة", "امسح ملفات من Movies أو الهاتف", "err"),
    ("Transient error", "خطأ مؤقت في الاتصال، هيعيد المحاولة", "تأكد من الإنترنت، لا حاجة لإجراء", "warn"),
    ("RESULT: FAILED", "فشل التشغيل", "راجع الخطأ السابق في السجل", "err"),
    ("quota", "تم تجاوز الحصة المسموحة للخدمة", "انتظر أو غيّر المفتاح", "warn"),
    ("timed? ?out", "انتهت مهلة الاتصال بالخدمة", "تأكد من سرعة الإنترنت", "warn"),
    ("ConnectionError|Connection refused|unreachable|Name or service not known", "فشل الاتصال بالإنترنت", "تأكد من الشبكة", "err"),
    ("ModuleNotFoundError", "مكتبة بايثون ناقصة", "ثبّتها بـ pip install اسم_المكتبة", "err"),
    ("FileNotFoundError", "ملف مطلوب غير موجود", "راجع اسم الملف في السطر الأصلي", "err"),
    ("PermissionError", "التطبيق لا يملك صلاحية الوصول للملف", "نفّذ termux-setup-storage", "err"),
    (r"\b401\b", "مفتاح API أو تسجيل الدخول غير صحيح", "راجع المفاتيح في config.json", "err"),
    (r"\b403\b", "ممنوع الوصول: الصلاحيات غير كافية", "راجع صلاحيات المفتاح", "err"),
    ("ffmpeg (not|failed)|(not|failed).*ffmpeg|ffprobe not", "مشكلة في أداة ffmpeg", "نفّذ pkg install ffmpeg", "err"),
    ("JSONDecodeError", "رد غير صالح من الخدمة", "السكربت بيعيد المحاولة", "warn"),
    ("Traceback", "حدث خطأ برمجي في السكربت", "ابعت آخر السطور للمطوّر", "err"),
    ("Error|Exception", "ظهرت رسالة خطأ في السجل", "راجع السطر الأصلي", "err"),
]
PROBLEMS = [(p, m) for p, m, h, s in RULES]
_RX = [(re.compile(p, re.I), m, h, s) for p, m, h, s in RULES]

TAIL = 1500000


def read_tail(path, n=TAIL):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read().decode("utf-8", "replace")
    except Exception:
        return ""


def last_chunk(text):
    """آخر تشغيل في السجل (تشغيل اللوحة أو تشغيل الكرون)."""
    i = max(text.rfind("--- NEW JOB"), text.rfind("##### RUN START"))
    return text[i:] if i >= 0 else text


def classify(line):
    if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", line):
        line = line[20:]
    for rx, m, h, s in _RX:
        if rx.search(line):
            return m, h, s
    return None


def scan_problems(text, limit=40):
    """يرجّع المشاكل مجمّعة ومرتبة بالأحدث، كل مشكلة برسالة عربية وحل."""
    out, idx = [], {}
    for ln in text.split(chr(10)):
        if len(ln) < 8:
            continue
        c = classify(ln)
        if not c:
            continue
        m, h, s = c
        if s == "info":
            continue
        t = ln[:19] if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", ln[:19]) else ""
        k = m
        if k in idx:
            it = out[idx[k]]
            it["count"] += 1
            it["time"] = t or it["time"]
            it["raw"] = ln.strip()[:220]
        else:
            idx[k] = len(out)
            out.append({"msg": m, "hint": h, "sev": s, "time": t, "count": 1,
                        "raw": ln.strip()[:220]})
    out.sort(key=lambda x: x["time"])
    return out[-limit:][::-1]


def _ts(line):
    try:
        return time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None


def _key(name):
    name = name.strip()
    m = re.match(r"^(image|audio|clip) scene (\d+)", name)
    if m:
        return (m.group(1), int(m.group(2)))
    return name


def _label(k):
    if isinstance(k, tuple):
        return KINDS[k[0]] + " " + str(k[1])
    return NAMES.get(k, k)


def _w(k):
    return WEIGHT.get(k[0] if isinstance(k, tuple) else k, 1)


def get_stages(log_file, custom_file, alive, rc):
    text = read_tail(log_file)
    chunk = last_chunk(text)
    if "--- STOPPED" in chunk:
        chunk = ""
    lines = chunk.split(chr(10))
    try:
        with open(custom_file, "r", encoding="utf-8") as f:
            cfg = json.load(f) or {}
    except Exception:
        cfg = {}
    started, done, last = {}, {}, -1
    for i, ln in enumerate(lines):
        m = re.search(r"== تمت مرحلة (الصورة|الصوت|المقطع) للمشهد (\d+)/\d+ \((\d+)", ln)
        if m:
            done[(AR[m.group(1)], int(m.group(2)))] = int(m.group(3))
            last = i
            continue
        m = re.search(r"== مرحلة (الصورة|الصوت|المقطع) للمشهد (\d+)/\d+", ln)
        if m:
            started.setdefault((AR[m.group(1)], int(m.group(2))), _ts(ln))
            last = i
            continue
        m = re.search(r"== STAGE DONE: (.+?) \((\d+)s\)", ln)
        if m:
            done[_key(m.group(1))] = int(m.group(2))
            last = i
            continue
        m = re.search(r"== STAGE: (.+)$", ln)
        if m:
            started.setdefault(_key(m.group(1)), _ts(ln))
            last = i
            continue
        if "بدء مهمة جديدة" in ln:
            started.setdefault("new_job", _ts(ln))
            last = i
    total = 0
    m = re.search(r"Proofread: (\d+)/(\d+) scenes", chunk)
    if m:
        total = int(m.group(2))
    if not total:
        try:
            total = int(cfg.get("scenes") or 0)
        except Exception:
            total = 0
    seen = [k[1] for k in list(started) + list(done) if isinstance(k, tuple)]
    total = max([total, 1] + seen)
    plan = ["health", "new_job"]
    for i in range(1, total + 1):
        for kind in ("image", "audio", "clip"):
            plan.append((kind, i))
    plan.append("concat")
    if cfg.get("upload_yt", True) or cfg.get("upload_facebook") or "upload" in started or "upload" in done:
        plan.append("upload")
    if cfg.get("upload_tiktok") or "tiktok" in started or "tiktok" in done:
        plan.append("tiktok")
    hi = -1
    for idx, k in enumerate(plan):
        if k in started or k in done:
            hi = idx
    out, wdone, current = [], 0.0, ""
    wtot = sum(_w(k) for k in plan)
    for idx, k in enumerate(plan):
        secs = None
        if k in done or idx < hi:
            state = "done"
            secs = done.get(k)
            wdone += _w(k)
        elif idx == hi:
            if alive:
                state = "running"
                current = _label(k)
                if started.get(k):
                    secs = int(time.time() - started[k])
            elif rc is not None and rc != 0:
                state = "error"
            else:
                state = "stopped"
        else:
            state = "waiting"
        out.append({"name": _label(k), "state": state, "secs": secs})
    problem = ""
    if hi >= 0 and (alive or (rc is not None and rc != 0)):
        for ln in reversed(lines[last + 1:]):
            c = classify(ln)
            if c and c[2] != "info":
                problem = c[0] + " — " + c[1]
                break
    if alive and hi < 0:
        current = "جاري البدء"
    cur_scene = 0
    for k in list(started) + list(done):
        if isinstance(k, tuple):
            cur_scene = max(cur_scene, k[1])
    return {"stages": out, "percent": int(wdone * 100 / wtot),
            "current": current, "problem": problem, "alive": alive,
            "scene": cur_scene, "scenes_total": total}
