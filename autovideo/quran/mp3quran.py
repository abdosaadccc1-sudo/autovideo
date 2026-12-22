"""تسجيلات MP3Quran: الكتالوج، توقيتات الآيات، وقص التلاوة."""
import json
import os
import subprocess
import threading
import time
import urllib.request

from autovideo import config

BASE = config.BASE
WORK = os.path.join(BASE, "work", "quran")
CATALOG = os.path.join(BASE, "quran_reciters.json")
API = "https://mp3quran.net/api/v3/ayat_timing"
UA = "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36"

EXCLUDED = (
    "عبدالباسط", "عبد الباسط", "الحصري", "الحصرى",
    "المنشاوي", "المنشاوى", "ماهر المعيقلي",
    "مشاري العفاسي"
)

READS_CACHE = os.path.join(WORK, "timing_reads.json")


def request(url):
    last = None
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return urllib.request.urlopen(req, timeout=90).read()
        except (OSError, TimeoutError) as e:
            last = e
            print("mp3quran retry %d: %r" % (i + 1, e), flush=True)
            time.sleep(5 * (i + 1))
    raise last


def catalog(path=None):
    with open(path or CATALOG, encoding="utf-8") as f:
        return json.load(f)


def all_recordings(path=None):
    result = []
    for reciter in catalog(path).get("reciters", []):
        name = str(reciter.get("name", ""))
        if any(x in name for x in EXCLUDED):
            continue
        for recording in reciter.get("recordings", []):
            rid = int(recording["id"])
            server = str(recording.get("server", "")).strip()
            if not server.startswith("https://"):
                continue
            result.append({
                "id": rid,
                "reciter_id": reciter.get("id"),
                "reciter": name,
                "rewaya": str(recording.get("name", "")),
                "server": server.rstrip("/") + "/",
                "surahs": [int(x) for x in recording.get("surah_list", [])],
            })
    return result


def _folder(u):
    u = str(u or "").strip().lower().split("://")[-1].rstrip("/")
    return u[4:] if u.startswith("www.") else u


def _parse_reads(raw):
    if isinstance(raw, dict):
        raw = next((v for v in raw.values() if isinstance(v, list)), [])
    result = {}
    for row in raw:
        try:
            key = _folder(row["folder_url"])
            count = int(row.get("soar_count") or 114)
            if key and count > 0:
                result[key] = (int(row["id"]), count)
        except Exception:
            continue
    return result


def timed_reads(cache_path=None, request_fn=None):
    """{رابط مجلد التسجيل: (رقم التوقيتات، عدد السور)} — بيتحدث مرة في الأسبوع."""
    cache_path = cache_path or READS_CACHE
    request_fn = request_fn or request
    fresh = (os.path.isfile(cache_path)
             and time.time() - os.path.getmtime(cache_path) < 7 * 86400)
    if not fresh:
        try:
            data = request_fn(API + "/reads")
            if _parse_reads(json.loads(data.decode("utf-8"))):
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                tmp = cache_path + ".%d_%d.part" % (os.getpid(), threading.get_ident())
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, cache_path)
        except Exception:
            if not os.path.isfile(cache_path):
                raise
    with open(cache_path, encoding="utf-8") as f:
        raw = json.load(f)
    return _parse_reads(raw)


def recordings(cache_path=None, catalog_path=None, request_fn=None):
    reads = timed_reads(cache_path, request_fn)
    result = []
    for item in all_recordings(catalog_path):
        hit = reads.get(_folder(item["server"]))
        if hit:
            item["read_id"], item["timed"] = hit
            result.append(item)
    result.sort(key=lambda x: x["timed"] < 114)   # الكامل الأول
    return result


def resolve(selector, cache_path=None, catalog_path=None, request_fn=None):
    if not str(selector).startswith("mp3q:"):
        raise ValueError("اختيار قديم أو غير صالح؛ اختر تسجيل MP3Quran")
    try:
        rid = int(str(selector).split(":", 1)[1])
    except Exception:
        raise ValueError("معرّف التسجيل غير صالح")
    for item in recordings(cache_path, catalog_path, request_fn):
        if item["id"] == rid:
            return item
    raise ValueError("التسجيل ده ملوش توقيتات آيات أو مش متاح، اختار قارئ تاني من القائمة")


def get_timing(read_id, surah, work=None, request_fn=None, cache_path=None,
               catalog_path=None):
    """توقيتات آيات سورة واحدة بالثواني {رقم الآية: (بداية, نهاية)}."""
    work = work or WORK
    request_fn = request_fn or request
    os.makedirs(work, exist_ok=True)
    read_id = next((x["read_id"] for x in recordings(cache_path, catalog_path, request_fn)
                    if x["id"] == read_id), read_id)
    cache = os.path.join(work, "mp3q_timing2_%d_%03d.json" % (read_id, surah))
    raw = None
    if os.path.isfile(cache):
        try:
            with open(cache, encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = None

    if raw is None:
        url = "%s?surah=%d&read=%d" % (API, surah, read_id)
        raw = json.loads(request_fn(url).decode("utf-8"))
        tmp = cache + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        os.replace(tmp, cache)

    rows = raw.get("data") if isinstance(raw, dict) else raw
    if isinstance(rows, dict):
        rows = rows.get("ayahs") or rows.get("data")
    if not isinstance(rows, list) or not rows:
        if os.path.isfile(cache):
            os.remove(cache)
        raise ValueError("لا توجد توقيتات آيات لهذا التسجيل والسورة")

    result = {}
    for row in rows:
        try:
            ayah = int(row.get("ayah", row.get("ayah_number")))
            start = float(row["start_time"])
            end = float(row["end_time"])
        except Exception:
            continue
        if start >= 0 and end > start:
            result[ayah] = (start / 1000.0, end / 1000.0)

    if not result:
        if os.path.isfile(cache):
            os.remove(cache)
        raise ValueError("التوقيتات غير صالحة")
    return result


def validate_range(selector, surah, first, last, cache_path=None, catalog_path=None,
                   request_fn=None, work=None):
    item = resolve(selector, cache_path, catalog_path, request_fn)
    surah, first, last = int(surah), int(first), int(last)
    if surah not in item["surahs"]:
        raise ValueError("التسجيل لا يحتوي على هذه السورة")
    if not (1 <= first <= last and last - first < 15):
        raise ValueError("نطاق الآيات غير صالح أو يتجاوز 15 آية")

    timing = get_timing(item["id"], surah, work, request_fn, cache_path, catalog_path)
    previous_start = -1
    previous_end = -1
    for n in range(first, last + 1):
        if n not in timing:
            raise ValueError("توقيت الآية %d غير متوفر؛ أُلغي الطلب" % n)
        start, end = timing[n]
        if start < previous_start or end <= start or start < previous_end - 0.25:
            raise ValueError("توقيتات الآيات غير متصلة أو غير مرتبة")
        previous_start, previous_end = start, end
    return item, timing


def surah_audio(item, surah, work=None, request_fn=None):
    work = work or WORK
    request_fn = request_fn or request
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, "mp3quran_read%d_%03d.mp3" % (item["id"], surah))
    if not os.path.isfile(path) or os.path.getsize(path) < 1000:
        url = item["server"] + "%03d.mp3" % surah
        data = request_fn(url)
        if len(data) < 1000:
            raise ValueError("ملف السورة من خادم التسجيل غير صالح")
        tmp = path + ".%d_%d.part" % (os.getpid(), threading.get_ident())
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    return path


def clip_ayah(item, surah, ayah, timing, work=None, runner=subprocess.run):
    work = work or WORK
    source = surah_audio(item, surah, work)
    start, end = timing[ayah]
    path = os.path.join(work, "mp3quran_read%d_%03d_%03d.mp3" % (item["id"], surah, ayah))
    if not os.path.isfile(path) or os.path.getsize(path) < 500:
        tmp = path + ".%d_%d.part" % (os.getpid(), threading.get_ident())
        runner(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-ss", "%.3f" % start, "-i", source,
                "-t", "%.3f" % (end - start),
                "-vn", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", tmp], check=True)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 500:
            raise ValueError("فشل قص الآية من التسجيل")
        os.replace(tmp, path)
    return path


def is_cbr(url):
    """التقديم السريع دقيق بس في الملفات ثابتة الجودة (CBR)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-262143"})
        d = urllib.request.urlopen(req, timeout=15).read(262144)
        i = 0
        if d[:3] == b"ID3":
            i = 10 + (d[6] << 21 | d[7] << 14 | d[8] << 7 | d[9])
        rates, frames = set(), 0
        while i + 4 < len(d) and frames < 200:
            h = d[i:i + 4]
            ver, layer = (h[1] >> 3) & 3, (h[1] >> 1) & 3
            br, sr = h[2] >> 4, (h[2] >> 2) & 3
            if h[0] != 0xFF or h[1] < 0xE0 or ver == 1 or layer != 1 or br in (0, 15) or sr == 3:
                if frames:
                    break
                i += 1
                continue
            kbps = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320) if ver == 3
                    else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))[br]
            hz = (44100, 48000, 32000)[sr] // {3: 1, 2: 2, 0: 4}[ver]
            size = (144 if ver == 3 else 72) * kbps * 1000 // hz + ((h[2] >> 1) & 1)
            if frames == 0 and (b"Xing" in d[i:i + size] or b"VBRI" in d[i:i + size]):
                return False
            rates.add(kbps)
            frames += 1
            i += size
        return frames >= 20 and len(rates) == 1
    except Exception:
        return False


def quick_clip(url, start, length, path, runner=subprocess.run):
    tmp = path + ".%d_%d.part" % (os.getpid(), threading.get_ident())
    try:
        runner(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-rw_timeout", "20000000", "-user_agent", UA,
                "-fflags", "+fastseek", "-ss", "%.3f" % start, "-i", url,
                "-t", "%.3f" % length,
                "-vn", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", tmp],
               check=True, timeout=90)
        if os.path.getsize(tmp) < max(500, length * 2000):
            return False
        os.replace(tmp, path)
        return True
    except Exception:
        return False
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)


def clip_range(selector, surah, first, last, work=None, runner=subprocess.run,
               cbr_fn=is_cbr, cache_path=None, catalog_path=None, request_fn=None):
    work = work or WORK
    item, timing = validate_range(selector, surah, first, last, cache_path, catalog_path,
                                  request_fn, work)
    start = timing[first][0]
    end = timing[last][1]
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, "mp3quran_preview_read%d_%03d_%03d-%03d.mp3"
                        % (item["id"], surah, first, last))
    if not os.path.isfile(path) or os.path.getsize(path) < 500:
        full = os.path.join(work, "mp3quran_read%d_%03d.mp3" % (item["id"], surah))
        if not os.path.isfile(full):   # الأسرع: الجزء المطلوب بس من السيرفر
            url = item["server"] + "%03d.mp3" % int(surah)
            if cbr_fn(url) and quick_clip(url, start, end - start, path, runner):
                return path
        source = surah_audio(item, int(surah), work, request_fn)
        tmp = path + ".%d_%d.part" % (os.getpid(), threading.get_ident())
        runner(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-ss", "%.3f" % start, "-i", source,
                "-t", "%.3f" % (end - start),
                "-vn", "-c:a", "libmp3lame", "-q:a", "2", "-f", "mp3", tmp], check=True)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 500:
            raise ValueError("فشل تجهيز معاينة التلاوة")
        os.replace(tmp, path)
    return path
