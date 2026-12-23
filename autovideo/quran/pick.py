"""اختيار المقطع العشوائي: سورة وآية وقارئ، مع سجل يمنع التكرار."""
import json
import os
import random
import re
import time
import urllib.request

import requests

from autovideo import config
from autovideo.quran import mp3quran, policy
from autovideo.quran.schedule import AYAT

HIST = os.path.join(config.BASE, "quran_history.json")
UA = {"User-Agent": "Mozilla/5.0"}

EXCLUDED_EVERYAYAH = {
    "Abdul_Basit_Murattal_192kbps",
    "Abdul_Basit_Mujawwad_128kbps",
    "Husary_128kbps",
    "Minshawy_Murattal_128kbps",
    "Maher_AlMuaiqly_64kbps",
    "Alafasy_128kbps",
}
# قائمة التسجيلات المتاحة؛ تحقق من حقوق كل تسجيل قبل النشر
REC = ["Abdul_Basit_Murattal_192kbps", "Abdul_Basit_Mujawwad_128kbps", "Husary_128kbps",
       "Minshawy_Murattal_128kbps", "Maher_AlMuaiqly_64kbps", "Alafasy_128kbps"]

AI_PROMPT = ("اختر آية واحدة تصلح بداية مقطع تلاوة قصير: تبدأ بمعنى مستقل ومفهوم.\n%s"
             '\nأجب JSON فقط: {"choice": رقم}')


def ayah_secs(rec, s, a, opener=None):
    """مدة الآية من حجم الملف (everyayah)."""
    kb = int(re.search(r"(\d+)kbps", rec).group(1))
    url = "https://everyayah.com/data/%s/%03d%03d.mp3" % (rec, s, a)
    opener = opener or (lambda u: urllib.request.urlopen(u, timeout=20))
    try:
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        n = int(opener(req).headers.get("Content-Length") or 0)
        if n:
            return n * 8 / (kb * 1000)
    except Exception:
        pass
    return 9.0


def range_for(rec, s, a, target, timing_fn=None):
    """آخر آية وعدد الثواني اللي بيغطيها المقطع المستهدف."""
    if str(rec).startswith("mp3q:"):
        timing_fn = timing_fn or mp3quran.get_timing
        timing = timing_fn(mp3quran.resolve(rec)["id"], s)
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


def load_hist(path=None):
    try:
        with open(path or HIST, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def add_hist(s, a, b, rec, path=None):
    h = load_hist(path)
    h.append({"surah": s, "from": a, "to": b, "reciter": rec,
              "t": time.strftime("%Y-%m-%d %H:%M")})
    with open(path or HIST, "w", encoding="utf-8") as f:
        json.dump(h, f, ensure_ascii=False)


def used(h, s, a, b):
    return any(x["surah"] == s and not (b < x["from"] or a > x["to"]) for x in h)


def _ayah_text(s, a, opener=None):
    opener = opener or (lambda u: urllib.request.urlopen(u, timeout=20))
    u = "https://api.alquran.cloud/v1/ayah/%d:%d/quran-uthmani" % (s, a)
    return json.loads(opener(urllib.request.Request(u, headers=UA)).read())["data"]["text"]


def ai_choose(cands, cfg=None, http=requests, opener=None, log=print):
    """Gemini بيختار رقم من المرشحين بس. لو مردش: أول مرشح (وهو أصلا عشوائي)."""
    cfg = config.CFG if cfg is None else cfg
    key = config.gemini_key(cfg)
    if not key:
        # مفتاح ناقص مش "مردش": لازم يبان باسمه بدل ما يتحول لاختيار عشوائي
        raise RuntimeError("gemini_key مش موجود في config.json - "
                           "اختيار الآية محتاج مفتاح Gemini")
    try:
        items = []
        for i, (s, a) in enumerate(cands):
            items.append("%d) %s" % (i + 1, _ayah_text(s, a, opener)[:200]))
        prompt = AI_PROMPT % "\n".join(items)
        r = http.post(
            "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
            % config.gemini_model(cfg),
            headers={"x-goog-api-key": key},
            json={"contents": [{"parts": [{"text": prompt}]}],
                  "generationConfig": {"responseMimeType": "application/json"}},
            timeout=60)
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        n = int(json.loads(re.sub(r"```(?:json)?", "", txt).strip())["choice"])
        if 1 <= n <= len(cands):
            log("اختيار الذكاء الاصطناعي: %d من %d" % (n, len(cands)))
            return cands[n - 1]
    except KeyError as e:
        # مفتاح أو حقل ناقص في الاستجابة: بنسمّي المفتاح والاستثناء
        log("Gemini مردش: KeyError على %s (%r) - اختيار عشوائي" % (e, e))
    except Exception as e:
        log("Gemini مردش: %s: %s - اختيار عشوائي" % (type(e).__name__, str(e)[:200]))
    return cands[0]


def random_pick(mins, hist_path=None, recs_fn=None, pick_fn=None, policy_allowed=None,
                log=print, validate_fn=None):
    """(سورة، من آية، لآخر آية، القارئ). بيرمي لو مفيش تسجيل صالح."""
    recs_fn = recs_fn or mp3quran.recordings
    pick_fn = pick_fn or ai_choose
    policy_allowed = policy_allowed or policy.allowed
    validate_fn = validate_fn or mp3quran.validate_range

    h = load_hist(hist_path)
    done = {(x["surah"], n) for x in h for n in range(x["from"], x["to"] + 1)}
    free = [(s, a) for s in range(1, 115) for a in range(1, AYAT[s - 1] + 1)
            if (s, a) not in done]
    if not free:   # المصحف كله اتنشر: دورة جديدة
        with open(hist_path or HIST, "w", encoding="utf-8") as f:
            json.dump([], f)
        return random_pick(mins, hist_path, recs_fn, pick_fn, policy_allowed, log, validate_fn)

    # حفص بس علشان نص الآيات وترقيمها يطابقوا التلاوة
    recs = [r for r in recs_fn() if "حفص" in r["rewaya"]]
    recs = [r for r in recs if policy_allowed(r["reciter"])]
    if not recs:
        raise RuntimeError("لا يوجد تسجيل متاح (برواية حفص ومسموح في quran_policy.json)")
    random.shuffle(recs)
    recent = {x["reciter"] for x in h[-3:]}
    recs.sort(key=lambda r: "mp3q:%d" % r["id"] in recent)

    first = pick_fn(random.sample(free, min(5, len(free))))
    spots = [first] + random.sample(free, min(3, len(free)))
    for s, a in spots:
        for r in [x for x in recs if s in x["surahs"]][:15]:
            rec = "mp3q:%d" % r["id"]
            try:
                b, _ = range_for(rec, s, a, mins * 60)
                end = a
                while end < b and (s, end + 1) not in done:
                    end += 1
                validate_fn(rec, s, a, end)
            except Exception:
                continue
            log("القارئ: %s" % r["reciter"])
            return s, a, end, rec
    raise RuntimeError("ملقتش تسجيل له توقيتات آيات دلوقتي، هيجرب الميعاد الجاي")
