import json, os, random, re, time, urllib.request
from quran_auto import AYAT
BASE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(BASE, "quran_history.json")
EXCLUDED_EVERYAYAH = {
    'Abdul_Basit_Murattal_192kbps',
    'Abdul_Basit_Mujawwad_128kbps',
    'Husary_128kbps',
    'Minshawy_Murattal_128kbps',
    'Maher_AlMuaiqly_64kbps',
    'Alafasy_128kbps',
}
REC = ["Abdul_Basit_Murattal_192kbps", "Abdul_Basit_Mujawwad_128kbps", "Husary_128kbps",
"Minshawy_Murattal_128kbps", "Maher_AlMuaiqly_64kbps", "Alafasy_128kbps"]  # قائمة التسجيلات المتاحة؛ تحقق من حقوق كل تسجيل قبل النشر
def ayah_secs(rec, s, a):
    kb = int(re.search(r"(\d+)kbps", rec).group(1))
    url = "https://everyayah.com/data/%s/%03d%03d.mp3" % (rec, s, a)
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        n = int(urllib.request.urlopen(req, timeout=20).headers.get("Content-Length") or 0)
        if n:
            return n * 8 / (kb * 1000)
    except Exception:
        pass
    return 9.0

def range_for(rec, s, a, target):
    if str(rec).startswith("mp3q:"):
        import mp3quran
        timing = mp3quran.get_timing(mp3quran.resolve(rec)["id"], s)
        if a not in timing:
            raise ValueError("توقيت الآية غير متوفر لهذا القارئ")
        secs, end = 0, a
        for i in range(a, min(AYAT[s - 1], a + 14) + 1):
            if i not in timing:
                break
            secs += timing[i][1] - timing[i][0]
            end = i
            if secs >= target:
                break
        return end, secs
    secs, end = 0, a
    for i in range(a, min(AYAT[s - 1], a + 14) + 1):
        secs += ayah_secs(rec, s, i)
        end = i
        if secs >= target:
            break
    return end, secs

def load_hist():
    try:
        return json.load(open(HIST, encoding="utf-8"))
    except Exception:
        return []

def add_hist(s, a, b, rec):
    h = load_hist()
    h.append({"surah": s, "from": a, "to": b, "reciter": rec, "t": time.strftime("%Y-%m-%d %H:%M")})
    json.dump(h, open(HIST, "w", encoding="utf-8"), ensure_ascii=False)

def used(h, s, a, b):
    return any(x["surah"] == s and not (b < x["from"] or a > x["to"]) for x in h)

def ai_choose(cands):
    """Gemini بيختار رقم من المرشحين بس. لو مردش: أول مرشح (وهو أصلا عشوائي)."""
    try:
        with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        items = []
        for i, (s, a) in enumerate(cands):
            u = "https://api.alquran.cloud/v1/ayah/%d:%d/quran-uthmani" % (s, a)
            r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            text = json.loads(urllib.request.urlopen(r, timeout=20).read())["data"]["text"]
            items.append("%d) %s" % (i + 1, text[:200]))
        prompt = ("اختر آية واحدة تصلح بداية مقطع تلاوة قصير: تبدأ بمعنى مستقل ومفهوم.\n" + "\n".join(items)
                  + '\nأجب JSON فقط: {"choice": رقم}')
        r = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
            % cfg.get("gemini_model", "gemini-3.6-flash"),
            data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                             "generationConfig": {"responseMimeType": "application/json"}}).encode(),
            headers={"x-goog-api-key": cfg["gemini_key"], "Content-Type": "application/json"})
        txt = json.loads(urllib.request.urlopen(r, timeout=60).read())["candidates"][0]["content"]["parts"][0]["text"]
        n = int(json.loads(re.sub(r"```(?:json)?", "", txt).strip())["choice"])
        if 1 <= n <= len(cands):
            print("اختيار الذكاء الاصطناعي: %d من %d" % (n, len(cands)), flush=True)
            return cands[n - 1]
    except Exception as e:
        print("Gemini مردش، اختيار عشوائي (%s)" % type(e).__name__, flush=True)
    return cands[0]


def random_pick(mins):
    import mp3quran
    h = load_hist()
    done = {(x["surah"], n) for x in h for n in range(x["from"], x["to"] + 1)}
    free = [(s, a) for s in range(1, 115) for a in range(1, AYAT[s - 1] + 1) if (s, a) not in done]
    if not free:   # المصحف كله اتنشر: دورة جديدة
        with open(HIST, "w", encoding="utf-8") as f:
            json.dump([], f)
        return random_pick(mins)
    # حفص بس علشان نص الآيات وترقيمها يطابقوا التلاوة
    recs = [r for r in mp3quran.recordings() if "حفص" in r["rewaya"]]
    import quran_policy
    recs = [r for r in recs if quran_policy.allowed(r["reciter"])]
    if not recs:
        raise RuntimeError("لا يوجد تسجيل متاح (برواية حفص ومسموح في quran_policy.json)")
    random.shuffle(recs)
    recent = {x["reciter"] for x in h[-3:]}
    recs.sort(key=lambda r: "mp3q:%d" % r["id"] in recent)
    first = ai_choose(random.sample(free, min(5, len(free))))
    spots = [first] + random.sample(free, min(3, len(free)))
    for s, a in spots:
        for r in [x for x in recs if s in x["surahs"]][:15]:
            rec = "mp3q:%d" % r["id"]
            try:
                b, _ = range_for(rec, s, a, mins * 60)
                end = a
                while end < b and (s, end + 1) not in done:
                    end += 1
                mp3quran.validate_range(rec, s, a, end)
            except Exception:
                continue
            print("القارئ:", r["reciter"], flush=True)
            return s, a, end, rec
    raise RuntimeError("ملقتش تسجيل له توقيتات آيات دلوقتي، هيجرب الميعاد الجاي")

# fixquran-v1
