#!/usr/bin/env python3
"""AutoVideo — يوتيوب وثائقي تلقائي (Gemini + Pollinations + edge-tts + ffmpeg)."""
import json, os, random, re, shutil, subprocess, sys, time, urllib.parse
import requests
from instagram_drive_uploader import (upload_instagram, cleanup_pending as ig_cleanup_pending,
                                      InstagramSkipped)
from uncertain import resolve_uncertain
from state_guard import reconcile

# الملف ده بيتشغّل من الكرون باسم __main__. من غير السطر اللي تحت، أي
# "import auto_video_candidate" من جوه av/uploaders هيعمل نسخة تانية من
# الملف، وبالتالي CFG و JOB_STYLE هيبقوا ديكتين مختلفين. السطر بيخلي
# الاسم الرسمي بيوصل لنفس الموديول اللي شغال.
sys.modules.setdefault("auto_video_candidate", sys.modules[__name__])

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "state.json")
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
WORK = os.path.join(BASE, "work")
os.makedirs(WORK, exist_ok=True)

GEMINI_MODEL = CFG.get("gemini_model", "gemini-3.6-flash")
VOICE = CFG.get("voice", "ar-EG-ShakirNeural")
SCENES = CFG.get("scenes", 15)
# قراءة دقة الفيديو من الإعدادات أو استخدام الافتراضي
_res = str(CFG.get('video_res', '1280x720')).lower().split('x')
try:
    VW, VH = int(_res[0]), int(_res[1])
except Exception:
    VW, VH = 1280, 720
FPS = 25
TT_W, TT_H = 720, 1280        # نسخة تيك توك العمودية

# قراءة الإعدادات المخصصة لو موجودة
CUSTOM_CFG = {}
if os.path.exists(os.path.join(BASE, "custom_settings.json")):
    try:
        CUSTOM_CFG = json.load(open(os.path.join(BASE, "custom_settings.json"), encoding="utf-8"))
    except Exception:
        pass

if "scenes" in CUSTOM_CFG: SCENES = int(CUSTOM_CFG["scenes"])
if "tts_rate" in CUSTOM_CFG: CFG["tts_rate"] = CUSTOM_CFG["tts_rate"]

# ---------- تسجيل بالوقت + إخفاء الأسرار ----------
_print = print
_SECRET_KEYS = ("key", "secret", "token", "password")

def _secrets():
    return [v for k, v in CFG.items()
            if isinstance(v, str) and len(v) >= 8 and any(w in k.lower() for w in _SECRET_KEYS)]

def redact(text):
    text = str(text)
    for s in _secrets():
        text = text.replace(s, "***")
    return re.sub(r"([?&]key=)[^&\s]+", r"\1***", text)

from ar_log import ar as _ar, install_stderr
install_stderr()

def print(*args, **kw):
    kw.pop("flush", None)
    _print(time.strftime("%Y-%m-%d %H:%M:%S"),
           _ar(redact(" ".join(str(a) for a in args))), flush=True, **kw)

JOB_STYLE = {"v": None}

from av.errors import GeminiTransientError, QuotaStop, PermanentError

def backoff(attempt, base=20, cap=900):
    return min(cap, base * (2 ** attempt))

# ---------- state ----------
from av.state import load, save

# ---------- سجل الفيديوهات ----------
HIST = os.path.join(BASE, "history.json")


def hist_load():
    if not os.path.exists(HIST):
        return []
    with open(HIST, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("history.json ليس قائمة صالحة")
    return data


def hist_add(job, saved=None, tt_file=None):
    """يحفظ History بمعرّف ثابت ومتطلبات التسليم الأصلية للمهمة."""
    rid = job.get("hist_id")
    if rid is None:
        rid = int(time.time() * 1000)
        job["hist_id"] = rid
    job["history_pending"] = True
    try:
        keep = ("topic", "topic_en", "title", "thumb_text", "sources",
                "style", "description", "tags", "hashtags", "chapters",
                "required_uploads", "save_local_required", "ig_caption")
        j = {k: job.get(k) for k in keep if k in job}
        j["scenes"] = [
            {"narration": x.get("narration", ""), "tts": x.get("tts", ""),
             "image_prompt": x.get("image_prompt", ""),
             "search_query": x.get("search_query", ""),
             "image": False, "audio": False, "clip": False}
            for x in job.get("scenes", [])
        ]
        want = job.get("required_uploads")
        if not isinstance(want, dict):
            want = {"yt": bool(CUSTOM_CFG.get("upload_yt", True)),
                    "fb": bool(CUSTOM_CFG.get("upload_facebook", False)),
                    "tt": bool(CUSTOM_CFG.get("upload_tiktok", False))}
        platform_copy = job.get("platform_copy")
        if not isinstance(platform_copy, dict):
            platform_copy = {}
        platform_copy = dict(platform_copy)
        platform_copy["instagram"] = {"caption": job.get("ig_caption", "")}
        try:
            _t = str(job.get("title") or job.get("topic") or "")
            _kw = job.get("tags") or job.get("keywords") or []
            if not isinstance(_kw, list):
                _kw = []
            if not platform_copy.get("youtube"):
                platform_copy["youtube"] = {"title": _t, "description": build_desc(job, "yt"), "tags": [str(x) for x in _kw]}
            if not platform_copy.get("facebook"):
                platform_copy["facebook"] = {"title": _t, "description": build_desc(job, "fb")}
            if not platform_copy.get("tiktok"):
                platform_copy["tiktok"] = {"text": (_t + "\n\n" + build_desc(job, "tt")).strip()}
        except Exception as _e:
            print("platform_copy build failed:", repr(_e)[:100], flush=True)
        rec = {
            "id": rid, "date": time.strftime("%Y-%m-%d %H:%M"),
            "title": job.get("title", ""), "topic": job.get("topic", ""),
            "scenes": len(job.get("scenes", [])),
            "yt": job.get("video_id") or None,
            "fb": job.get("fb_video_id") or None,
            "tt": bool(job.get("tiktok_done")),
            "ig": job.get("ig_media_id") or None,
            "ig_media_id": job.get("ig_media_id") or None,
            "ig_caption": job.get("ig_caption", ""),
            "want": {k: bool(want.get(k, False)) for k in ("yt", "fb", "tt", "ig")},
            "platform_copy": platform_copy,
            "save_local": bool(job.get("save_local_required", False)),
            "saved": saved or job.get("saved_file"),
            "tt_file": tt_file or job.get("tt_file"),
            "redo_of": job.get("redo_of"), "job": j
        }
        h = hist_load()
        h = [x for x in h if x.get("id") != rid]
        h.append(rec)
        tmp = HIST + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(h[-200:], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, HIST)
        job["history_pending"] = False
        print("History saved:", rec["title"])
        return True
    except Exception as e:
        job["history_pending"] = True
        print("History save failed:", repr(e)[:100])
        return False


def gemini(prompt):
    key = CFG.get("gemini_key")
    if not key or key == "ضع_مفتاح_جيميني_الجديد_هنا":
        raise PermanentError("مفتاح Gemini غير موجود أو لم يتم تحديثه في config.json")

    models = [GEMINI_MODEL]
    for m in (CFG.get("gemini_fallbacks") or []):
        if isinstance(m, str) and m and m not in models:
            models.append(m)

    last_error = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
        for attempt in range(3):
            try:
                r = requests.post(url, headers=headers, json=body, timeout=120)
                status = r.status_code
                if status == 429:
                    raise QuotaStop("Gemini quota exhausted (429)")
                if 400 <= status < 500 and status not in (408, 425):
                    raise PermanentError(f"Gemini HTTP {status}: {str(r.text)[:150]}")
                if status >= 500 or status in (408, 425):
                    raise GeminiTransientError(f"Gemini HTTP {status}")
                r.raise_for_status() if hasattr(r, "raise_for_status") else None
                payload = r.json()
                txt = payload["candidates"][0]["content"]["parts"][0]["text"]
                txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
                result = json.loads(txt)
                if not isinstance(result, (dict, list)):
                    raise ValueError("Gemini returned unexpected JSON")
                return result
            except (QuotaStop, PermanentError):
                raise
            except Exception as e:
                last_error = e
                print(f"Gemini temporary error (model={model}):", repr(e)[:120])
                if attempt < 2:
                    time.sleep(5)
        if model != models[-1]:
            print(f"Gemini model {model} exhausted retries, switching to fallback")
    raise GeminiTransientError("فشل Gemini بعد كل المحاولات: " + str(last_error)[:150])

def _int(v, default):
    try:
        n = int(float(v))
        return n if n > 0 else default
    except (TypeError, ValueError):
        return default


def load_custom():
    try:
        d = json.load(open(os.path.join(BASE, "custom_settings.json"), encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def wipe_work():
    """يحذف ملفات العمل المؤقتة المعروفة فقط، ويحافظ على Quran وfinal.mp4 والمجهول."""
    os.makedirs(WORK, exist_ok=True)

    exact_files = {
        "list.txt",
        "intro_n.mp4",
        "final_m.mp4",
        "final_tt.mp4",
        "thumb_bg.jpg",
        "thumb_frame.jpg",
        "thumb.jpg",
    }
    patterns = (
        re.compile(r"^[0-9]+[.](?:jpg|mp3|mp4|txt)$"),
        re.compile(r"^[0-9]+_src[.]mp4$"),
        re.compile(r"^[0-9]+_[b-h][.]jpg$"),
        re.compile(r"^[A-Za-z0-9_-]+_n[.]mp4$"),
    )

    removed = 0
    for entry in os.scandir(WORK):
        name = entry.name

        # لا ندخل أي مجلدات، خصوصًا Quran، ولا نحذف final.mp4.
        if entry.is_dir(follow_symlinks=False):
            continue
        if name == "final.mp4":
            continue

        known_temp = name in exact_files or any(
            pattern.fullmatch(name) for pattern in patterns
        )
        if not known_temp:
            continue

        try:
            os.unlink(entry.path)
            removed += 1
        except OSError as e:
            raise PermanentError(
                "تعذر حذف الملف المؤقت %s: %s" % (name, e)
            )

    print("Work cleanup: removed", removed, "known temporary files; preserved Quran, final.mp4 and unknown files.")


TOPIC_AREAS = [
    "ألغاز تاريخية لم تُحل", "حضارات اندثرت فجأة", "ظواهر علمية غريبة",
    "الفضاء والكواكب والمركبات", "أعماق المحيطات", "قصص نجاة حقيقية",
    "أماكن مهجورة ومغلقة", "اكتشافات أثرية حديثة", "اختراعات غيّرت العالم",
    "حيوانات نادرة وغريبة", "كوارث طبيعية كبرى", "عقل الإنسان وجسمه",
    "شخصيات تاريخية غامضة", "براكين وصحاري وكهوف", "حوادث غامضة موثقة"]
FORMATS = [
    'قصة سردية متسلسلة بحبكة وذروة',
    'قائمة: 5 حقائق مذهلة عن الموضوع، كل حقيقة في مشهد أو أكثر',
    'أسئلة وأجوبة: يطرح سؤالا في كل مشهد ثم يجيب عنه',
    'مقارنة بين شيئين أو فترتين أو نظريتين مع تحليل الفروق',
    'لغز: يبدأ بسؤال غامض ثم يكشف الحل تدريجيا',
    'ماذا لو: سيناريو افتراضي مبني على حقائق علمية',
    'أسطورة مقابل حقيقة: يعرض الشائع عن الموضوع ثم يكشف ما ثبت فعلا وما لم يثبت',
    'رحلة زمنية: يتتبع الموضوع عبر محطات زمنية مع شرح كيف تغيّر الفهم',
    'تحقيق وثائقي: يطرح لغزا ثم يستعرض الأدلة المتاحة ويتحفظ على غير المؤكد',
    'خلف الكواليس: ما لا يعرفه الناس عن كيف حدث الشيء ولماذا']

IMAGE_STYLES = [
    'cinematic documentary photography, warm golden tones, soft natural light, 35mm lens, shallow depth of field',
    'cinematic documentary photography, cool teal and orange color grade, dramatic lighting, 35mm lens',
    'moody cinematic photography, desaturated earthy tones, volumetric light, film grain, wide angle',
    'high contrast cinematic photography, deep shadows, muted blue palette, realistic, sharp focus']




def _topic_key(t):
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(t))
    t = strip_tashkeel(t)
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    t = re.sub(r"[^\u0621-\u064Aa-zA-Z0-9 ]", " ", t)
    return " ".join(t.split()).lower()


def _is_repeat(topic, used):
    k = _topic_key(topic)
    if not k:
        return False
    kw = set(k.split())
    for u in used:
        uk = _topic_key(u)
        if not uk:
            continue
        if k == uk:
            return True
        uw = set(uk.split())
        small = min(len(kw), len(uw))
        if small >= 2 and len(kw & uw) / small >= 0.75:
            return True
    return False


def _minutes(custom):
    """مدة الفيديو: لو التشغيل من الكرون (AV_SCHED=1) ناخد مدة اليوم من schedule.json،
    وإلا من إعدادات اللوحة."""
    if os.environ.get("AV_SCHED"):
        try:
            d = json.load(open(os.path.join(BASE, "schedule.json"), encoding="utf-8"))
            e = (d.get("days") or {}).get(str((time.localtime().tm_wday + 1) % 7)) or {}
            m = float(e.get("mins") or 0)
            if m > 0:
                return m
        except Exception:
            pass
    return custom.get("minutes")


def _words_for(minutes, scenes_count, default):
    """كلمات المشهد الواحد من المدة المطلوبة (التعليق العربي ≈ 135 كلمة/دقيقة)."""
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return default
    if m <= 0 or scenes_count <= 0:
        return default
    return max(25, min(160, int(m * 135 / scenes_count)))


def _script_prompt(head, topic_line, scenes_count, words, fmt):
    schema = ('أعد JSON بهذا الشكل فقط:\n'
              '{"topic": "الاسم بالعربية (English name)", "title": "...", "thumb_text": "...", '
              '"description": "...", "tags": ["..."], "hashtags": ["#هاشتاج"],\n'
              '"scenes": [{"chapter": "...", "narration": "...", "search_query": "2-4 English words naming the '
              'concrete main subject of THIS scene and always including its specific name, e.g. Great Pyramid Giza; '
              'never generic words alone. Choose the most visually identifiable subject explicitly '
              'described in THIS scene narration; use its exact proper name when available. '
              'Avoid broad categories such as nature, history, science, or landscape. '
              'Do not add subjects, locations, or details absent from the narration. '
              'Keep the query focused on one main visual subject", '
              '"image_prompt": "English, 15-25 words, literally depicts the exact visual content '
              'of THIS scene narration, with the same specific place, objects, and animals. '
              'Do not invent or substitute subjects. Photorealistic, no text"}]}')
    return (head + "\n" + topic_line + "\n"
            "اكتب السيناريو بالعربية الفصحى المبسطة في " + str(scenes_count) +
            " مشهدا، كل مشهد حوالي " + str(words) + " كلمة للتعليق الصوتي.\n"
            "شكل الفيديو: " + fmt + "\n"
            "اكتب جملا واضحة وقصيرة (حتى ١٥ كلمة) بعلامات ترقيم سليمة، بدون أقواس أو رموز، "
            "ليسهل نطقها بصوت آلي.\n"
            "ابدأ أول مشهد بسؤال صادم أو معلومة غريبة، وانهِ بسؤال للمشاهد، واختم آخر مشهد بجملة: "
            "لو عجبك المحتوى، لا تنسى الاشتراك وتفعيل زر الجرس.\n"
            "العنوان: احترافي وجذاب بحد أقصى 70 حرفا، فيه كلمة مفتاحية قوية أو سؤال يثير الفضول، "
            "بدون مبالغة كاذبة. الوصف: أول جملة افتتاحية قوية تشد المشاهد (أول 125 حرفا هي اللي بتظهر)، "
            "بعدها 2 إلى 3 جمل تلخص الفيديو بمعلومات صحيحة، وفي الآخر سؤال يحفز التعليقات. "
            "ابدأ الوصف بالكلمة المفتاحية الرئيسية للموضوع في أول 60 حرفا. "
            "لا تكتب روابط ولا أسماء منصات داخل الوصف لأنها بتتضاف تلقائيا. "
            "الهاشتاجات 5: ثلاثة منتشرة في نفس المجال واثنان خاصان بالموضوع، بدون تكرار. "
            "اجعل الكلمات المفتاحية (tags) دقيقة جداً ومبنية على أكثر ما يبحث عنه الناس في هذا الموضوع (SEO)، وليس مجرد كلمات عامة.\n" + schema)


def proofread(data):
    """تدقيق لغوي: إملاء ونحو وترقيم، من غير تغيير المعنى."""
    if not CFG.get("proofread", True):
        return data
    try:
        orig = [x["narration"] for x in data["scenes"]]
        inp = json.dumps({"title": data["title"], "description": data.get("description", ""),
                          "thumb_text": data.get("thumb_text", ""),
                          "scenes": [{"narration": t} for t in orig]}, ensure_ascii=False)
        res = gemini(
            "أنت مدقق لغوي عربي محترف. صحّح الأخطاء الإملائية والنحوية والمطبعية وعلامات الترقيم "
            "في النص التالي (الهمزات، التاء المربوطة والهاء، الألف المقصورة، الضاد والظاء، "
            "الكلمات المكررة، ركاكة التركيب)، واستبدل الكلمات العامية والأجنبية الدخيلة بمقابلها "
            "الفصيح المبسط، دون تغيير المعنى ودون حذف أو إضافة أي معلومة، وبنفس عدد المشاهد "
            "وطول كل مشهد تقريبا. لا تغيّر السؤال في أول مشهد ولا الجملة الختامية في آخر مشهد. "
            'أعد JSON فقط بهذا الشكل: {"title": "...", "description": "...", "thumb_text": "...", '
            '"scenes": [{"narration": "..."}]}\n\n' + inp)
        sc = res.get("scenes", []) if isinstance(res, dict) else []
        if len(sc) != len(orig):
            print("Proofread skipped: bad response shape")
            return data
        ok = 0
        for old, new in zip(data["scenes"], sc):
            t = (new.get("narration") or "").strip() if isinstance(new, dict) else ""
            if t and 0.75 <= len(t) / max(1, len(old["narration"])) <= 1.3 \
                    and word_recall(old["narration"], t) >= 0.6:
                old["narration"] = t
                ok += 1
        for k in ("title", "description", "thumb_text"):
            v = res.get(k)
            if isinstance(v, str) and v.strip():
                data[k] = v.strip()
        print("Proofread: %d/%d scenes" % (ok, len(orig)))
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        print("Proofread skipped:", repr(e)[:80])
    return data


# ---------- فحص الصوت ----------
def has_audio(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=codec_type", "-of", "csv=p=0", path])
        return b"audio" in out
    except Exception:
        return False


def mean_volume(path, ss=None, t=None):
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats"]
    if ss is not None:
        cmd += ["-ss", "%.2f" % ss]
    if t is not None:
        cmd += ["-t", "%.2f" % t]
    cmd += ["-i", path, "-vn", "-af", "volumedetect", "-f", "null", "-"]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=900)
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", r.stderr.decode("utf-8", "replace"))
    if not m:
        return None
    return float("-inf") if m.group(1) == "-inf" else float(m.group(1))


def voice_ok(path, ss=0.2, t=None):
    v = mean_volume(path, ss, t)
    return v is not None and v > -50.0


def silent_scenes(path, job):
    """أرقام المشاهد (من 0) اللي صوت التعليق فيها ضايع في الفيديو النهائي."""
    t = 0.0
    ip = f"{WORK}/intro_n.mp4"
    if os.path.exists(ip):
        t += duration(ip)
    bad = []
    for i in range(len(job["scenes"])):
        d = duration(f"{WORK}/{i}.mp4")
        if not voice_ok(path, t + 0.3, max(0.5, d - 1.0)):
            bad.append(i)
        t += d
    return bad


# ---------- job جديد ----------
def _cf_image(prompt, path, use_owl_reference=False):
    """توليد صورة عبر Cloudflare (التدوير والـ retry في cf_image.py)."""
    try:
        import cf_image
        ref = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "assets", "owl_reference.jpg")
        return cf_image.generate(prompt, path, VW, VH, CFG,
                                 ref if use_owl_reference else None, log=print)
    except Exception as e:
        print("Cloudflare image failed:", repr(e)[:80])
        return False


def _gen_thumb_bg(topic):
    """إنشاء خلفية افتتاحية بملابس وبيئة مناسبة مع تثبيت هوية البومة بالمرجع."""
    topic = str(topic or "").strip()
    t = topic.lower()

    environments = [
        (("بحر", "بحري", "سمك", "أسماك", "محيط", "غوص", "sea", "ocean", "fish"),
         "underwater blue ocean, colorful coral reefs, tropical fish and bubbles",
         "blue professional diving suit, oxygen tank and diving mask"),
        (("صحراء", "رمال", "كثبان", "جمل", "desert", "sand"),
         "golden desert dunes, cactus plants and bright warm sunlight",
         "desert explorer outfit, khaki hat and sunglasses"),
        (("فضاء", "كوكب", "نجوم", "مجرة", "رائد", "space", "planet", "stars"),
         "outer space with stars, beautiful planets and purple nebula clouds",
         "white astronaut suit with a clear glass helmet"),
        (("غابة", "أشجار", "غابات", "forest", "jungle", "trees"),
         "lush green forest, dense trees and tropical leaves",
         "green explorer vest and practical explorer hat"),
        (("ثلج", "جليد", "شتاء", "قطب", "snow", "ice", "winter"),
         "snowy mountain landscape, falling snowflakes and snow-covered pine trees",
         "bright red winter jacket, wool hat and warm scarf"),
        (("مدينة", "شوارع", "مباني", "city", "street", "buildings"),
         "beautiful modern city street, tall buildings and warm sunset",
         "bright yellow hoodie and a small backpack"),
    ]

    env = "cinematic educational environment related to: " + topic
    outfit = "smart topic-appropriate explorer clothing"
    for keywords, scene, clothes in environments:
        if any(word in t for word in keywords):
            env, outfit = scene, clothes
            break

    prompt = (
        "Create a polished high quality 3D animated YouTube opening image, "
        "16:9 landscape composition, 1280x720. "
        "MAIN CHARACTER: use the supplied owl reference image as the identity reference. "
        "Preserve the exact same owl identity, face shape, eye appearance, round black glasses, "
        "feather colors and proportions. Never redesign or replace the owl. "
        "The owl is a cute friendly 3D cartoon host with large round expressive eyes "
        "behind its round black glasses and a gentle smile, looking directly at camera. "
        "Show one owl only, large, sharp and clearly visible near the center. "
        "Its clothing may change to: " + outfit + ". "
        "BACKGROUND environment: " + env + ". "
        "Make the scene bright, colorful, cheerful and appealing to children and families. "
        "Keep the owl face and glasses unobstructed. "
        "Keep the far right area visually calm and dark enough for later graphic overlays. "
        "Leave the lower area suitable for a caption overlay. "
        "No text, no letters, no numbers, no typography, no logos, no social icons, "
        "no watermark, no extra characters."
    )

    if _cf_image(prompt, f"{WORK}/thumb_bg.jpg", use_owl_reference=True):
        print("✅ تم إنشاء خلفية الافتتاحية باستخدام Cloudflare 4B ومرجع البومة")
        return True

    print("❌ فشل إنشاء الخلفية عبر Cloudflare؛ لن يتم استخدام خدمة بديلة")
    return False





def _delivery_policy(job):
    required = job.get("required_uploads")
    if not isinstance(required, dict):
        required = {
            "yt": bool(CUSTOM_CFG.get("upload_yt", True)),
            "fb": bool(CUSTOM_CFG.get("upload_facebook", False)),
            "tt": bool(CUSTOM_CFG.get("upload_tiktok", False)),
            "ig": bool(CUSTOM_CFG.get("upload_instagram", False)),
        }
        job["required_uploads"] = required
    job["save_local_required"] = bool(job.get(
        "save_local_required", CUSTOM_CFG.get("save_local", True)))
    return required


def _platform_complete(job, required):
    return (
        (not required.get("yt") or bool(job.get("video_id"))) and
        (not required.get("fb") or bool(job.get("fb_video_id"))) and
        (not required.get("tt") or bool(job.get("tiktok_done"))) and
        (not required.get("ig") or bool(job.get("ig_media_id")))
    )


def _has_uncertain_upload(job):
    return any(job.get(k) for k in (
        "yt_upload_uncertain", "fb_upload_uncertain", "tiktok_upload_uncertain",
        "ig_publish_uncertain"))

def _recent_topics_from_history(limit=60):
    import re as _re
    try:
        h = json.load(open(os.path.join(BASE, "history.json"), encoding="utf-8"))
    except Exception:
        return []
    out = []
    for x in (h if isinstance(h, list) else []):
        t = str(x.get("topic") or "").strip()
        if not t:
            continue
        n = _re.sub(r"[\u064B-\u065F\u0670]", "", t)
        if n.startswith("سورة") or "القرآن" in n or "Quran" in t:
            continue
        out.append(t)
    return out[-limit:]

def _pick_area(st):
    recent = list(st.get("recent_areas", []))[-3:]
    pool = [a for a in TOPIC_AREAS if a not in recent] or TOPIC_AREAS
    a = random.choice(pool)
    st["recent_areas"] = (recent + [a])[-3:]
    return a

def new_job(st):
    current = st.get("job")
    if current and (
        not current.get("uploaded")
        or current.get("history_pending")
        or current.get("yt_upload_uncertain")
        or current.get("fb_upload_uncertain")
        or current.get("tiktok_upload_uncertain")
        or current.get("ig_publish_uncertain")
        or current.get("ig_upload_uncertain")
        or current.get("drive_cleanup_pending")
    ):
        raise PermanentError("هناك مهمة سابقة غير مكتملة؛ تم منع إنشاء مهمة جديدة حفاظًا على الملفات والحالة")

    custom = load_custom()
    topic = custom.get("topic")
    manual = isinstance(topic, str) and bool(topic.strip())
    rid = custom.get("redo_id")

    # Recover a Redo request left behind after state save.
    if (rid and current and current.get("uploaded")
            and not current.get("history_pending")
            and str(current.get("redo_of")) == str(rid)):
        c2 = dict(custom)
        c2.pop("redo_id", None)
        tmp_cfg = os.path.join(BASE, "custom_settings.json.tmp")
        try:
            with open(tmp_cfg, "w", encoding="utf-8") as f:
                json.dump(c2, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_cfg, os.path.join(BASE, "custom_settings.json"))
        except Exception as e:
            raise PermanentError("تعذر استكمال استعادة طلب Redo القديم: " + str(e))
        custom = c2
        rid = None
        print("تم استهلاك طلب Redo سابق؛ منعنا تكراره.")

    if rid:
        rec = next((h for h in hist_load() if str(h.get("id")) == str(rid)), None)
        if rec and rec.get("job") and rec["job"].get("scenes"):
            j = json.loads(json.dumps(rec["job"]))
            for sc in j["scenes"]:
                sc["image"] = sc["audio"] = sc["clip"] = False
            j["final"] = False
            j["uploaded"] = False
            j["history_pending"] = False
            j["redo_of"] = rec["id"]
            required_uploads = {
                "yt": bool(custom.get("upload_yt", True)),
                "fb": bool(custom.get("upload_facebook", False)),
                "tt": bool(custom.get("upload_tiktok", False)),
            }
            # Keep the legacy schema when Instagram is not selected; old tests and
            # older jobs expect exactly yt/fb/tt. Add ig only when requested.
            if bool(custom.get("upload_instagram", False)):
                required_uploads["ig"] = True
            j["required_uploads"] = required_uploads
            j["save_local_required"] = bool(custom.get("save_local", True))
            j["hist_id"] = None
            j["video_id"] = None
            j["fb_video_id"] = None
            j["tiktok_done"] = False
            for key in ("ig_media_id", "ig_publish_uncertain", "ig_upload_uncertain",
                        "drive_file_id", "drive_cleanup_pending", "ig_creation_id", "ig_caption"):
                j.pop(key, None)
            for flag in ("yt_upload_uncertain", "fb_upload_uncertain", "tiktok_upload_uncertain"):
                j.pop(flag, None)
            _delivery_policy(j)
            st["job"] = j
            save(st)
            try:
                c2 = dict(custom)
                c2.pop("redo_id", None)
                tmp_cfg = os.path.join(BASE, "custom_settings.json.tmp")
                with open(tmp_cfg, "w", encoding="utf-8") as f:
                    json.dump(c2, f, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_cfg, os.path.join(BASE, "custom_settings.json"))
            except Exception as e:
                raise PermanentError("تم حفظ مهمة Redo لكن تعذر تحديث الإعدادات: " + str(e))
            wipe_work()
            _gen_thumb_bg(j.get("topic", ""))
            print("إعادة إنتاج فيديو من السجل:", j.get("title"))
            return
        print("Redo id not found in history - making a new video")
        try:
            c2 = dict(custom)
            c2.pop("redo_id", None)
            with open(os.path.join(BASE, "custom_settings.json"), "w", encoding="utf-8") as f:
                json.dump(c2, f, ensure_ascii=False)
        except Exception as e:
            raise PermanentError("تعذر تحديث إعداد إعادة الإنتاج: " + str(e))
    used_list = _recent_topics_from_history(60)
    if manual:
        topic = topic.strip()
        head = "اكتب سيناريو فيديو وثائقي عن الموضوع المطلوب بأسلوب راوٍ مشوّق."
        fmt = "قصة سردية متسلسلة"
        scenes_count = _int(custom.get("scenes"), SCENES)
        words = _int(custom.get("words"), _int(CFG.get("words"), 60))
        words = _words_for(_minutes(custom), scenes_count, words)
    else:
        head = "اختر موضوعا مثيرا وحقيقيا لفيديو معلومات وثائقي، موضوعا جديدا تماما."
        fmts = [f for f in FORMATS if f != st.get("last_fmt")] or FORMATS
        fmt = random.choice(fmts)
        st["last_fmt"] = fmt
        scenes_count = SCENES
        words = _words_for(_minutes(custom), scenes_count, _int(CFG.get("words"), 60))

    data = None
    for attempt in range(4):
        if manual:
            topic_line = "الموضوع المطلوب: " + topic
        else:
            topic_line = ("المجال المقترح هذه المرة: " + _pick_area(st) + "\n"
                          "مواضيع سبق استخدامها (ممنوع تكرارها أو اختيار موضوع قريب منها): "
                          + ("، ".join(used_list[-60:]) or "لا يوجد"))
        d = gemini(_script_prompt(head, topic_line, scenes_count, words, fmt))
        if not (isinstance(d, dict) and isinstance(d.get("scenes"), list) and d["scenes"]
                and d.get("topic") and d.get("title")):
            print("Script response malformed - retrying")
            continue
        if manual or not _is_repeat(d["topic"], used_list):
            data = d
            break
        print("Topic already used (%s) - asking for another" % d["topic"])
        used_list.append(d["topic"])
    if data is None:
        raise PermanentError("Gemini مرجّعش موضوع جديد بعد 4 محاولات")

    data = fact_check(data)
    data = proofread(data)
    data = add_tashkeel(data)

    scenes = [{"narration": s["narration"], "tts": s.get("tts", ""),
               "image_prompt": s["image_prompt"], "search_query": s.get("search_query", ""),
               "image": False, "audio": False, "clip": False} for s in data["scenes"]]
    st["job"] = {
        "topic": data["topic"],
        "topic_en": (re.search(r"\(([^)]+)\)", data["topic"]) or [None, ""])[1], "title": data["title"],
        "thumb_text": data.get("thumb_text", ""),
        "sources": data.get("sources", []), "style": random.choice(IMAGE_STYLES),
        "description": data.get("description", ""), "tags": data.get("tags", []),
        "hashtags": data.get("hashtags", []),
        "chapters": [x.get("chapter", "") for x in data["scenes"]],
        "scenes": scenes, "final": False, "uploaded": False,
        "required_uploads": {
            "yt": bool(custom.get("upload_yt", True)),
            "fb": bool(custom.get("upload_facebook", False)),
            "tt": bool(custom.get("upload_tiktok", False)),
            "ig": bool(custom.get("upload_instagram", False)),
        },
        "save_local_required": bool(custom.get("save_local", True)),
        "history_pending": False, "thumb_done": False, "quote_done": False}
    save(st)
    wipe_work()
    _gen_thumb_bg(data["topic"])

# ---------- صور ----------




def _try_unsplash(query, out_path):
    """يحاول يجيب صورة من Unsplash لو المفتاح موجود."""
    key = CFG.get("unsplash_key")
    if not key:
        return False
    import requests
    try:
        r = requests.get("https://api.unsplash.com/search/photos",
                         params={"query": query, "per_page": 3, "client_id": key},
                         timeout=30)
        if not r.ok:
            return False
        data = r.json()
        if not data.get("results"):
            return False
        img_url = data["results"][0]["urls"]["regular"]
        r2 = requests.get(img_url, timeout=60)
        if r2.ok and len(r2.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r2.content)
            return True
    except Exception:
        pass
    return False



def _try_pixabay_photo(query, out_path):
    """يحاول يجيب صورة من Pixabay لو المفتاح موجود."""
    key = CFG.get("pixabay_key")
    if not key:
        return False
    import requests
    try:
        r = requests.get("https://pixabay.com/api/",
                         params={"key": key, "q": query, "image_type": "photo", "per_page": 3},
                         timeout=30)
        if not r.ok:
            return False
        data = r.json()
        if not data.get("hits"):
            return False
        img_url = data["hits"][0]["largeImageURL"]
        r2 = requests.get(img_url, timeout=60)
        if r2.ok and len(r2.content) > 5000:
            with open(out_path, "wb") as f:
                f.write(r2.content)
            return True
    except Exception:
        pass
    return False


_SCENES = {}
_SHOT_SUFFIX = ["", ", wide establishing shot", ", close-up detail", ", different angle, dramatic lighting", ", low angle shot", ", aerial view", ", macro detail, shallow depth of field", ", silhouette, golden hour"]


def _img_ok(path):
    # يرفض الصورة الصغيرة أو الفاضية أو السودا/البيضا
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            im.load()
            if im.width < 640 or im.height < 360:
                return False
            st = ImageStat.Stat(im.convert("L").resize((64, 36)))
            return st.stddev[0] > 6 and 12 < st.mean[0] < 245
    except Exception:
        return False


def _make_ai_shots(i, s):
    # AI shots per scene: ~1 per ai_shot_len seconds, capped by ai_shots (max 8).
    # Stops early if 2 shots in a row fail (e.g. daily quota exhausted).
    style = JOB_STYLE.get("v") or CFG.get("image_style") or IMAGE_STYLES[0]
    base = s["image_prompt"] + ", " + style + ", photorealistic, highly detailed, no text, no watermark"
    shot_len = float(CFG.get("ai_shot_len", 5.0))
    cap = max(2, min(int(CFG.get("ai_shots", 5)), 8))
    n = cap
    try:
        n = max(2, min(cap, int(round(duration(f"{WORK}/{i}.mp3") / shot_len))))
    except Exception:
        pass
    n = min(n, len(_SHOT_SUFFIX))
    letters = ["", "_b", "_c", "_d", "_e", "_f", "_g", "_h"]
    names = [f"{WORK}/{i}{l}.jpg" for l in letters]
    for p in names:
        try:
            os.remove(p)
        except OSError:
            pass
    good = []
    fails = 0
    for k in range(n):
        ok = False
        for attempt in (1, 2):
            if _cf_image(base + _SHOT_SUFFIX[k], names[k]) and _img_ok(names[k]):
                ok = True
                break
        if ok:
            good.append(names[k])
            fails = 0
        else:
            print(f"Scene {i + 1}: AI shot {k + 1} failed")
            try:
                os.remove(names[k])
            except OSError:
                pass
            fails += 1
            if fails >= 2 and good:
                print(f"Scene {i + 1}: stopping shots early after 2 failures")
                break
    if not good:
        return False
    if names[0] not in good:
        os.replace(good[0], names[0])
    return True

def make_image(i, s):
    import stock_pick
    _SCENES[i] = s
    try:
        os.remove(f"{WORK}/{i}_src.mp4")
    except OSError:
        pass
    vid = None if CFG.get("ai_first", True) else stock_pick.pick_video(CFG, GEMINI_MODEL, WORK, JOB_STYLE.get("topic_en", ""),
                                s.get("search_query") or s.get("image_prompt", "").split(",")[0],
                                f"{WORK}/{i}_src.mp4", log=print)
    if vid:
        try:
            os.remove(f"{WORK}/{i}.jpg")
        except OSError:
            pass
        print(f"✅ Scene {i + 1}: using stock video; skipping image search")
        return

    if CFG.get("ai_first", True):
        try:
            if _make_ai_shots(i, s):
                print(f"✅ Scene {i + 1}: AI shots (Cloudflare)")
                return
        except Exception as e:
            print("AI shots failed, falling back:", repr(e)[:80])
    if CFG.get("ai_first", True):
        _make_ai_image(i, s)
        return
    import commons_pick
    photo = commons_pick.pick_photo(CFG, GEMINI_MODEL, WORK, JOB_STYLE.get("topic_en", ""),
                                    s.get("search_query") or s.get("image_prompt", "").split(",")[0],
                                    f"{WORK}/{i}.jpg", log=print)
    if not photo:
        # نجرب Pixabay للصور
        if _try_pixabay_photo(s.get("search_query") or s.get("image_prompt", "").split(",")[0], f"{WORK}/{i}.jpg"):
            print(f"✅ Scene {i+1}: using Pixabay image")
            return
        # نجرب Unsplash لو موجود
        if _try_unsplash(s.get("search_query") or s.get("image_prompt", "").split(",")[0], f"{WORK}/{i}.jpg"):
            print(f"✅ Scene {i+1}: using Unsplash image")
            return
        # مفيش صورة: صورة AI كحل أخير
        try:
            _make_ai_image(i, s)
        except Exception as e:
            if not vid:
                raise
            print("AI image failed, scene %d continues with stock video only: %s" % (i + 1, repr(e)[:60]))
def _make_ai_image(i, s):
    from io import BytesIO
    from PIL import Image
    path = f"{WORK}/{i}.jpg"
    style = JOB_STYLE.get("v") or CFG.get("image_style") or IMAGE_STYLES[0]
    prompt = s["image_prompt"] + ", " + style + ", photorealistic, highly detailed, no text, no watermark"
    
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt)}?width={VW}&height={VH}&nologo=true&seed={random.randint(1, 9999999)}"
    
    if _cf_image(prompt, path):
        print(f"Valid image saved (Cloudflare): {path}")
        return
    for attempt in range(1, 6):
        try:
            r = requests.get(url, timeout=180)
            if r.status_code in (429, 402, 503):
                print(f"Image limit ({r.status_code}); waiting 30s...")
                time.sleep(30)
                continue
            if not r.ok:
                raise ValueError(f"HTTP {r.status_code}")
                
            with Image.open(BytesIO(r.content)) as im:
                im.verify()
            with Image.open(BytesIO(r.content)) as im:
                im.load()
                if im.width < 640 or im.height < 360:
                    raise ValueError(f"image too small: {im.size}")
                rgb = im.convert("RGB")
                out = BytesIO()
                rgb.save(out, format="JPEG", quality=92)
            data = out.getvalue()
            if len(data) < 5000:
                raise ValueError("image file too small")
            with open(path, "wb") as w:
                w.write(data)
            print(f"Valid image saved: {path}")
            return
        except Exception as e:
            print(f"Image scene {i+1} attempt {attempt}/5 failed: {e}")
            time.sleep(10)
            
    for j in range(i - 1, -1, -1):
        prev = f"{WORK}/{j}.jpg"
        if os.path.exists(prev) and os.path.getsize(prev) > 5000:
            shutil.copyfile(prev, path)
            print(f"Scene {i+1}: image failed, reused image of scene {j+1}")
            return
    raise Exception("فشل توليد الصور")


# ---------- أدوات فيديو ----------
def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", path])
    return float(out.strip())

def _win_fonts():
    """خطوط عربية على ويندوز — المشروع كان بيقرا من /system/fonts بتاع أندرويد."""
    import glob as _wg
    root = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    names = ("tahoma.ttf", "segoeui.ttf", "trado.ttf", "arial.ttf")
    out = [os.path.join(root, n) for n in names]
    try:
        out += sorted(_wg.glob(os.path.join(root, "*Arabic*.ttf")))
    except Exception:
        pass
    return [q for q in out if os.path.exists(q)]

_SUBFONT = None
def sub_font():
    global _SUBFONT
    if _SUBFONT is None:
        import glob
        c = [os.path.join(BASE, "font.ttf")]
        c += sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf"))
        c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
        c += _win_fonts()
        _SUBFONT = False
        for f in c:
            if os.path.exists(f):
                try:
                    from PIL import ImageFont
                    _SUBFONT = (os.path.dirname(f),
                                ImageFont.truetype(f, 20).getname()[0])
                    break
                except Exception:
                    pass
    return _SUBFONT

def sub_filter(i):
    vtt = f"{WORK}/{i}.vtt"
    if not CFG.get("subs", True) or not os.path.exists(vtt):
        return ""
    ft = sub_font()
    if not ft:
        return ""
    sty = CFG.get("sub_style", "box")
    if sty == "yellow":
        base = ("FontSize=22,Bold=1,PrimaryColour=&H0000DDFF,"
                "OutlineColour=&H00000000,BackColour=&H80000000,"
                "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=32")
    else:
        base = ("FontSize=22,Bold=1,PrimaryColour=&H00FFFFFF,"
                "OutlineColour=&H00000000,BackColour=&H80000000,"
                "BorderStyle=1,Outline=3,Shadow=2,Alignment=2,MarginV=40")
    st = "FontName=%s," % ft[1] + base
    return f",subtitles={vtt}:fontsdir={ft[0]}:force_style='{st}'"

def _review_scene(i):
    # مراجعة صارمة للمشهد بعد التركيب. بترجع قايمة مشاكل (فاضية = سليم)
    import re as _re
    out = f"{WORK}/{i}.mp4"
    mp3 = f"{WORK}/{i}.mp3"
    probs = []
    try:
        if not os.path.exists(out) or os.path.getsize(out) < 50000:
            return ["ملف المشهد ناقص أو صغير"]
        d = duration(out)
        exp = duration(mp3) + 0.4
        if abs(d - exp) > 0.6:
            probs.append("المدة %.1f بعيدة عن الصوت %.1f" % (d, exp))
        if not has_audio(out):
            probs.append("مفيش صوت")
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", out, "-vf",
                            "blackdetect=d=1.0:pix_th=0.10,freezedetect=n=0.001:d=2",
                            "-an", "-f", "null", "-"], capture_output=True, text=True, timeout=300)
        blk = sum(float(x) for x in _re.findall(r"black_duration:\s*([\d.]+)", r.stderr))
        frz = sum(float(x) for x in _re.findall(r"freeze_duration:\s*([\d.]+)", r.stderr))
        if blk >= 1.0:
            probs.append("شاشة سودا %.1f ثانية" % blk)
        if frz > d * 0.9:
            probs.append("الصورة متجمدة")
    except Exception as e:
        print("Scene review skipped:", repr(e)[:80])
        return []
    return probs


def make_clip(i):
    probs = []
    for attempt in (1, 2, 3):
        if attempt == 3:
            # آخر محاولة: لو المشهد بفيديو ستوك مرفوض نبدله بصور Cloudflare
            src = f"{WORK}/{i}_src.mp4"
            sc = _SCENES.get(i)
            if sc and os.path.exists(src):
                try:
                    if _make_ai_shots(i, sc):
                        os.remove(src)
                        print(f"Scene {i + 1}: stock video rejected, using AI shots")
                except Exception as e:
                    print("AI fallback failed:", repr(e)[:80])
        try:
            os.remove(f"{WORK}/{i}.mp4")
        except OSError:
            pass
        _make_clip_safe(i)
        probs = _review_scene(i)
        if not probs:
            return
        print(f"⚠️ مراجعة المشهد {i + 1} فشلت (محاولة {attempt}/3): " + "; ".join(probs))
    if CFG.get("strict_review", True):
        raise PermanentError(f"المشهد {i + 1} فشل في المراجعة: " + "; ".join(probs))


def _make_clip_safe(i):
    try:
        return _make_clip(i)
    except subprocess.CalledProcessError:
        v = f"{WORK}/{i}.vtt"
        if os.path.exists(v):
            print("Subtitles failed on scene", i + 1, "- retrying without")
            os.rename(v, v + ".off")
            return _make_clip(i)
        raise



def _make_clip(i):
    import shots
    shots.make_clip_shots(WORK, i, VW, VH, FPS, sub_filter(i), float(CFG.get("shot_len", 8)), float(CFG.get("xfade", 0.5)))
def _normalize_clip(src, dst):
    """يحوّل intro/outro لنفس مواصفات المشاهد (حجم/fps/صوت ستيريو 44.1k)."""
    vf = (f"scale={VW}:{VH}:force_original_aspect_ratio=decrease,"
          f"pad={VW}:{VH}:(ow-iw)/2:(oh-ih)/2,fps={FPS},setsar=1,format=yuv420p")
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", src]
    if has_audio(src):
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", dst]
    subprocess.run(cmd, check=True)



def _make_intro_outro_from_images(kind):
    """ينشئ فيديو intro/outro من صور في assets/<kind>/ أو من Cloudflare AI كاحتياطي"""
    import glob
    src_dir = os.path.join(BASE, "assets", kind)
    imgs = []
    if os.path.isdir(src_dir):
        imgs = sorted(glob.glob(os.path.join(src_dir, "*.jpg")) + glob.glob(os.path.join(src_dir, "*.png")))
    
    # لو مفيش صور في assets، نجرب نعمل صورة بـ Cloudflare AI
    if not imgs:
        try:
            ai_img = os.path.join(WORK, kind + "_ai.jpg")
            prompt = f"cinematic {kind} title screen, dark background, elegant, no text, 16:9"
            if _cf_image(prompt, ai_img):
                imgs = [ai_img]
                print(f"Created {kind} image from AI")
        except Exception as e:
            print(f"Failed to create {kind} AI image: {e}")
    
    if not imgs:
        return None
    
    out = os.path.join(WORK, kind + "_n.mp4")
    img = imgs[0]
    vf = (f"scale={VW}:{VH}:force_original_aspect_ratio=increase,crop={VW}:{VH},"
          f"zoompan=z='min(zoom+0.0015,1.5)':d=125:s={VW}x{VH}:fps={FPS},setsar=1,format=yuv420p")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-loop", "1", "-i", img,
                        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-t", "3",
                        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-r", str(FPS),
                        "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                        out], check=True)
        return out
    except Exception as e:
        print(f"Failed to create {kind} from image: {e}")
        return None


def _concat_parts(job):
    lst = f"{WORK}/list.txt"
    parts = [f"{WORK}/{i}.mp4" for i in range(len(job["scenes"]))]
    home = BASE
    for name in ("intro", "outro"):
        p = f"{home}/{name}.mp4"
        if os.path.exists(p):
            n = f"{WORK}/{name}_n.mp4"
            try:
                _normalize_clip(p, n)
            except Exception as e:
                print(name, "skipped (normalize failed):", repr(e)[:80])
                continue
            if name == "intro":
                parts.insert(0, n)
            else:
                parts.append(n)
        else:
            # نحاول نعمل من الصور
            n = _make_intro_outro_from_images(name)
            if n:
                if name == "intro":
                    parts.insert(0, n)
                else:
                    parts.append(n)
                print(f"Created {name} from images")
    
    out = f"{WORK}/final.mp4"
    
    # --- إضافة الـ Watermark ---
    # نستخدم ملف وسيط عشان نضيف النص
    wm_out = f"{WORK}/final_wm.mp4"
    text_wm = "تعلم واكتشف"
    # النص بالعربي، بنستخدم خط عربي موجود في النظام
    import glob as _g
    font_candidates = (_g.glob("/system/fonts/*Arabic*.ttf") + _g.glob("/system/fonts/*Naskh*.ttf")
                       + _win_fonts())
    font_file = font_candidates[0] if font_candidates else "tahoma.ttf"
    _font_arg = font_file.replace("\\", "/").replace(":", "\\:")
    # ffmpeg 9 بيرفض المسار اللي فيه نقطتين (C:) جوه drawtext، فبننسخ الخط
    # جنب السكريبت ونستخدم اسمه بس، مع تشغيل ffmpeg من نفس الفولدر.
    try:
        import shutil as _shutil
        _local_font = os.path.join(BASE, "wm_font.ttf")
        if os.path.isfile(font_file) and os.path.abspath(font_file) != os.path.abspath(_local_font):
            _shutil.copyfile(font_file, _local_font)
        if os.path.isfile(_local_font):
            _font_arg = "wm_font.ttf"
    except Exception as _fe:
        print("watermark font copy skipped:", repr(_fe)[:80])
    
    # نضع النص في الركن الأيمن السفلي مع خلفية شفافة
    drawtext_filter = (
        f"drawtext=fontfile={_font_arg}:"
        f"text='{text_wm}':"
        f"fontcolor=white@0.7:fontsize=28:"
        f"box=1:boxcolor=black@0.4:boxborderw=8:"
        f"x=w-tw-20:y=h-th-20"
    )
    
    # لو عندنا مشهد واحد بس، نعمل concat عادي
    if len(parts) <= 1:
        open(lst, "w").write("".join(f"file '{x}'\n" for x in parts))
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "concat", "-safe", "0", "-i", lst,
                        "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", wm_out], check=True)
        
        # نطبق الـ Watermark على الفيديو النهائي
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-i", wm_out, "-vf", drawtext_filter,
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", out], check=True, cwd=BASE)
        os.remove(wm_out)
        return out

    # بناء فلتر xfade ديناميكي
    # كل مشهد مدته = مدة الفيديو بتاعه
    inputs = []
    for p in parts:
        inputs.extend(["-i", p])
    
    filter_parts = []
    durs = [duration(p) for p in parts]
    
    # نجهز الفيديو (v) والصوت (a) لكل مشهد
    for i in range(len(parts)):
        filter_parts.append(
            f"[{i}:v]scale={VW}:{VH}:force_original_aspect_ratio=decrease,"
            f"pad={VW}:{VH}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{i}];")
        filter_parts.append(
            f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS[a{i}];")
    
    # دمج الفيديوهات بـ xfade
    curr_v = "v0"
    curr_a = "a0"
    curr_dur = durs[0]
    
    fade_dur = 0.5  # مدة التلاشي بين كل مشهدين
    
    for i in range(1, len(parts)):
        next_v = f"vx{i}"
        next_a = f"ax{i}"
        offset = curr_dur - fade_dur
        
        # فيديو
        # اختيار انتقال عشوائي من قائمة الانتقالات السينمائية
        trans_list = ["fade", "smoothleft", "smoothright", "circleopen", "fadeblack", "slideup", "slidedown", "wipeleft"]
        trans = random.choice(trans_list)
        filter_parts.append(f"[{curr_v}][v{i}]xfade=transition={trans}:duration={fade_dur}:offset={offset:.2f}[{next_v}];")
        # صوت (نستخدم acrossfade)
        filter_parts.append(f"[{curr_a}][a{i}]acrossfade=d={fade_dur}[{next_a}];")
        
        curr_v = next_v
        curr_a = next_a
        curr_dur = curr_dur + durs[i] - fade_dur

    filter_complex = "".join(filter_parts).rstrip(";")
    
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
    cmd.extend(inputs)
    cmd.extend(["-filter_complex", filter_complex, "-map", f"[{curr_v}]", "-map", f"[{curr_a}]",
                "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", wm_out])
    
    subprocess.run(cmd, check=True)
    
    # نطبق الـ Watermark على الفيديو النهائي
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                    "-i", wm_out, "-vf", drawtext_filter,
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", out], check=True, cwd=BASE)
    os.remove(wm_out)
    return out

def add_music(path):
    mus = os.path.join(BASE, "music.mp3")
    if not CFG.get("music", True) or not os.path.exists(mus):
        print("Music skipped (no music.mp3)")
        return
    vol = CFG.get("music_vol", 0.3)
    tmp = f"{WORK}/final_m.mp4"
    # تحسين الـ Ducking: بنخلي الموسيقى توطى بسرعة (attack=10) وترجع بالراحة (release=800)
    # وبنستخدم threshold أعلى شوية عشان متتأثرش بأي صوت خفيف
    fc = (f"[0:a]asplit=2[sc][vo];[1:a]volume={vol}[m];"
          "[m][sc]sidechaincompress=threshold=0.05:ratio=10:attack=10:release=800[duck];"
          "[vo][duck]amix=inputs=2:duration=first:normalize=0[a]")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-i", path, "-stream_loop", "-1", "-i", mus,
                        "-filter_complex", fc, "-map", "0:v", "-map", "[a]",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-shortest", tmp], check=True)
        os.replace(tmp, path)
        print("Music added (enhanced ducking)")
    except Exception as e:
        print("Music failed, keeping original:", repr(e)[:80])
        if os.path.exists(tmp):
            os.remove(tmp)



def add_sfx(path):
    import glob as _glob
    if not CFG.get("sfx", False):
        return
    boom = os.path.join(BASE, "sfx", "boom.wav")
    whoosh = os.path.join(BASE, "sfx", "whoosh.wav")
    if not os.path.exists(boom):
        return
    
    scenes = sorted(_glob.glob(f"{WORK}/[0-9]*.mp4"), key=lambda x: int(os.path.basename(x).split(".")[0]) if os.path.basename(x).split(".")[0].isdigit() else 9999)
    if not scenes: return
    
    t = 0.0
    delays = []
    durs = []
    for sc in scenes:
        delays.append(t)
        d = duration(sc)
        durs.append(d)
        t += d
        
    vol = float(CFG.get("sfx_vol", 0.55))
    inputs = ["-i", path, "-i", boom]
    if os.path.exists(whoosh):
        inputs.extend(["-i", whoosh])
        has_whoosh = True
    else:
        has_whoosh = False
        
    filter_parts = []
    sfx_mixes = []
    
    for i, dly in enumerate(delays):
        filter_parts.append(f"[1:a]adelay={int(dly*1000)}|{int(dly*1000)},volume={vol}[b{i}];")
        sfx_mixes.append(f"[b{i}]")
        if has_whoosh and i < len(scenes) - 1:
            w_time = dly + durs[i] - 1.0
            if w_time > 0:
                filter_parts.append(f"[2:a]adelay={int(w_time*1000)}|{int(w_time*1000)},volume={vol*0.8}[w{i}];")
                sfx_mixes.append(f"[w{i}]")
                
    if not sfx_mixes: return
    sfx_inputs_str = "".join(sfx_mixes)
    filter_parts.append(f"{sfx_inputs_str}amix=inputs={len(sfx_mixes)}:duration=longest:normalize=0[sfx_all];")
    filter_parts.append("[0:a][sfx_all]amix=inputs=2:duration=first:normalize=0[a]")
    fc = "".join(filter_parts)
    
    tmp = f"{WORK}/final_sfx.mp4"
    try:
        cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"] + inputs + ["-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", tmp]
        subprocess.run(cmd, check=True)
        os.replace(tmp, path)
        print("SFX added (booms + whoosh)")
    except Exception as e:
        print("SFX failed, keeping original:", repr(e)[:80])
        if os.path.exists(tmp): os.remove(tmp)

def _finalize_audio(path):
    """يضبط مستوى الصوت النهائي ويحط faststart. لو فشل يسيب الفيديو زي ما هو."""
    if not CFG.get("loudnorm", True):
        return
    tmp = f"{WORK}/final_ln.mp4"
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", path,
                        "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                        "-movflags", "+faststart", tmp], check=True)
        os.replace(tmp, path)
        print("Loudness normalized + faststart")
    except Exception as e:
        print("Loudnorm failed, keeping original:", repr(e)[:80])
        if os.path.exists(tmp):
            os.remove(tmp)


def concat(job):
    out = _concat_parts(job)
    bad = silent_scenes(out, job)   # قبل الموسيقى، عشان الموسيقى ماتغطيش على صوت ضايع
    if bad:
        raise PermanentError("صوت التعليق ضايع في الفيديو النهائي عند المشاهد: "
                             + ", ".join(str(i + 1) for i in bad))
    add_sfx(out)
    add_music(out)
    _finalize_audio(out)
    return out

def check_video(path, job=None):
    if not os.path.exists(path) or os.path.getsize(path) < 100000:
        raise ValueError("final video missing or too small")
    out = subprocess.check_output(["ffprobe", "-v", "error",
                                   "-show_entries", "stream=codec_type",
                                   "-of", "csv=p=0", path]).decode().split()
    if "video" not in out or "audio" not in out:
        raise ValueError("final video lacks video or audio stream: " + ",".join(out))
    d = duration(path)
    if job:
        exp = 0.0
        for i in range(len(job["scenes"])):
            try:
                exp += duration(f"{WORK}/{i}.mp4")
            except Exception:
                pass
        if exp and d < exp * 0.9:
            raise ValueError("final video shorter than scenes: %.1fs vs %.1fs" % (d, exp))
    chk = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
                          "-i", path, "-f", "null", "-"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800)
    err = chk.stderr.decode("utf-8", "replace").strip()
    if chk.returncode != 0 or err:
        raise ValueError("final video failed decode check: " + err[:200])
    print("Video verified: %.1f seconds" % d)

# ---------- رفع ----------
def _links_block(plat):
    try:
        with open(os.path.join(BASE, "social_links.json"), encoding="utf-8") as f:
            L = json.load(f)
    except Exception:
        return ""
    icons = {"yt": "▶️", "fb": "👍", "tt": "🎵", "ig": "📸"}
    names = (("yt", "يوتيوب"), ("fb", "فيسبوك"), ("tt", "تيك توك"), ("ig", "إنستجرام"))
    clickable = plat in ("yt", "fb")
    rows = []
    for k, nm in names:
        d = L.get(k) or {}
        val = (d.get("url") if clickable else d.get("handle")) or d.get("handle") or d.get("url") or ""
        if val:
            rows.append("%s %s: %s" % (icons[k], nm, val))
    if not rows:
        return ""
    return "\n\n📲 تابعنا على كل المنصات:\n" + "\n".join(rows)
def _ig_deliver(job, required, final, st):
    """خطوة رفع إنستجرام واحدة. بترجع "ok" أو "skipped" أو "failed".

    التخطي (فيديو أطول من حد إنستجرام) مش فشل: مفيش عدّاد محاولات، مفيش
    إشعار فشل، وإنستجرام بيتشال من متطلبات المهمة دي عشان تخلص عادي بدل
    ما تفضل معلقة للأبد.
    """
    try:
        if not str(job.get("ig_caption") or "").strip():
            job["ig_caption"] = _ig_caption(job)
        upload_instagram(job, final, st, CFG, save_callback=save)
        return "ok"
    except InstagramSkipped as _skip:
        print(str(_skip))
        required["ig"] = False
        job["required_uploads"] = required
        job["ig_skipped"] = "duration"
        return "skipped"
    except Exception as _ie:
        job["ig_attempts"] = int(job.get("ig_attempts") or 0) + 1
        job["ig_last_error"] = repr(_ie)[:300]
        _igmax = int(CFG.get("ig_max_attempts", 3))
        print("Instagram upload failed (attempt %s/%s): %s" % (job["ig_attempts"], _igmax, repr(_ie)[:200]))
        try:
            notify("⚠️ فشل رفع إنستجرام (محاولة %s/%s): %s" % (job["ig_attempts"], _igmax, repr(_ie)[:120]))
        except Exception:
            pass
        if job["ig_attempts"] >= _igmax:
            required["ig"] = False
            job["required_uploads"] = required
            print("Instagram skipped for this job after repeated failures; job will finish")
        return "failed"
    finally:
        save(st)


def _ig_caption(job):
    title = str(job.get("title") or job.get("topic") or "").strip()
    desc = str(job.get("description") or "").strip()
    first = desc.split("\n\n")[0].strip()[:350]
    tags = " ".join(str(x).strip() for x in (job.get("hashtags") or [])[:5] if str(x).strip())
    parts = [title, first, "💬 رأيك إيه؟ اكتبه في التعليقات", "🔔 تابع الصفحة عشان يوصلك كل جديد"]
    cap = "\n\n".join(x for x in parts if x) + _links_block("ig")
    return (cap + "\n\n" + tags).strip()[:2200]


def _build_desc_orig(job, plat=None):
    if plat == "tt":
        try:
            _d = str(job.get("description") or "").strip().split("\n\n")[0].strip()[:220]
            _tg = " ".join(str(x).strip() for x in (job.get("hashtags") or [])[:5] if str(x).strip())
            _p = [_d, "💬 رأيك إيه؟ اكتبه في التعليقات", "❤️ تابعني عشان يوصلك كل جديد"]
            return ("\n\n".join(x for x in _p if x) + _links_block("tt") + "\n\n" + _tg).strip()
        except Exception:
            pass
    home = BASE
    intro_d = 0.0
    if os.path.exists(f"{home}/intro.mp4"):
        try:
            intro_d = duration(f"{home}/intro.mp4")
        except Exception:
            pass
    t, lines = intro_d, []
    if intro_d >= 10:
        lines.append("0:00 المقدمة")
    for i, c in enumerate(job.get("chapters", [])):
        ts = 0 if (i == 0 and intro_d < 10) else t
        m, sec = divmod(int(ts), 60)
        lines.append(f"{m}:{sec:02d} {c}")
        try:
            t += duration(f"{WORK}/{i}.mp3") + 0.4
        except Exception:
            break
    out = job["description"]
    if len(lines) >= 3:
        out += "\n\n⏱ الفصول:\n" + "\n".join(lines)
    srcs = [x for x in job.get("sources", []) if x.get("url")]
    if srcs:
        out += "\n\n📚 مراجع للاستزادة:\n" + "\n".join(
            "- %s: %s" % (x["title"], x["url"]) for x in srcs[:3])
    try:
        cr = json.load(open(f"{WORK}/credits.json", encoding="utf-8"))
        if cr:
            out += "\n\n📷 الصور من ويكيميديا كومنز:\n" + "\n".join(
                "- %s%s (%s) %s" % (c["title"], " - " + c["artist"] if c.get("artist") else "",
                                    c["license"], c["url"]) for c in cr[:12])
    except Exception:
        pass
    _cta = {"yt": "👍 لو الفيديو أفادك: لايك + اشتراك وفعّل زر الجرس 🔔\n💬 أكتر معلومة فاجأتك إيه؟ اكتبها في التعليقات",
            "fb": "👍 تابع الصفحة وشارك الفيديو مع حد يهمه الموضوع\n💬 رأيك إيه؟ اكتبه في التعليقات"}
    out += "\n\n" + _cta.get(plat, _cta["yt"])
    if CFG.get("channel_url"):
        out += "\n" + CFG["channel_url"]
    out += _links_block(plat)
    out += "\n\n" + " ".join(job.get("hashtags", [])[:3])
    return out.strip()

def build_desc(job, plat=None):
    import random as _r
    j = dict(job)
    tags = [str(x).strip() for x in (job.get("hashtags") or []) if str(x).strip()]
    if "#تعلم_واكتشف" not in tags:
        tags = ["#تعلم_واكتشف"] + tags
    j["hashtags"] = tags
    out = _build_desc_orig(j, plat)
    old = "👍 لو الفيديو أفادك: لايك + اشتراك وفعّل زر الجرس 🔔\n💬 أكتر معلومة فاجأتك إيه؟ اكتبها في التعليقات"
    alts = [old,
            "🔔 اشترك وفعّل الجرس عشان يوصلك كل جديد\n💬 قولّنا رأيك في التعليقات",
            "👍 لايك لو استفدت، وشارك الفيديو مع حد يحتاجه\n💬 إيه المعلومة اللي عجبتك؟ اكتبها تحت"]
    return out.replace(old, _r.choice(alts))


def _find_uploaded(h, title):
    try:
        c = requests.get("https://www.googleapis.com/youtube/v3/channels",
                         params={"part": "contentDetails", "mine": "true"},
                         headers=h, timeout=30).json()
        pl = c["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        it = requests.get("https://www.googleapis.com/youtube/v3/playlistItems",
                          params={"part": "snippet", "playlistId": pl, "maxResults": 5},
                          headers=h, timeout=30).json()
        for x in it.get("items", []):
            if x["snippet"]["title"] == title[:100]:
                return x["snippet"]["resourceId"]["videoId"]
    except Exception:
        pass
    return None

def _yt_headers():
    import time as _t
    waits = [5, 15, 30, 60]
    last = None
    for i in range(len(waits) + 1):
        try:
            tok = requests.post("https://oauth2.googleapis.com/token", data={
                "client_id": CFG["yt_client_id"], "client_secret": CFG["yt_client_secret"],
                "refresh_token": CFG["yt_refresh_token"],
                "grant_type": "refresh_token"}, timeout=60)
            tok.raise_for_status()
            return {"Authorization": "Bearer " + tok.json()["access_token"]}
        except (requests.ConnectionError, requests.Timeout) as e:
            last = e
            if i < len(waits):
                print("YouTube token network error, retry %d in %ds" % (i + 1, waits[i]))
                _t.sleep(waits[i])
    raise last


def upload(job, path, st=None):
    """رفع على يوتيوب. التنفيذ في av/uploaders/youtube.py."""
    import uploaders
    return uploaders.upload_youtube(job, path, st=st, save_callback=save)


def _fb_thumb_path(job):
    """صورة غلاف فيسبوك (1200x630) أو None لو فشلت. التنفيذ في av/uploaders/facebook.py."""
    from av.uploaders.facebook import _fb_thumb_path as _impl
    return _impl(job)


def upload_facebook(job, video_path, st=None):
    """رفع على فيسبوك. التنفيذ في av/uploaders/facebook.py."""
    import uploaders
    return uploaders.upload_facebook(job, video_path, st=st, save_callback=save)


def upload_tiktok(job, video_path, st=None):
    """رفع على تيك توك. التنفيذ في av/uploaders/tiktok.py.

    النسخة في av بترفع PermanentError لما النتيجة تبقى غير مؤكدة (exit 75).
    مسار الكرون بيعرف الحالة دي من العلامة المحفوظة في job، فبترجع None هنا
    بدل ما الاستثناء يطلع ويغيّر مسار التشغيل.
    """
    import uploaders
    try:
        return uploaders.upload_tiktok(job, video_path, st=st, save_callback=save)
    except PermanentError as e:
        print("TikTok:", e)
        return None


def _save_local(src, prefix):
    """ينسخ الفيديو إلى Downloads باسم فريد دون استبدال أي ملف سابق."""
    try:
        dst = os.path.expanduser("~/storage/downloads")
        os.makedirs(dst, exist_ok=True)
        stem = "%s_%s" % (prefix, time.strftime("%Y%m%d_%H%M%S"))
        out = os.path.join(dst, stem + ".mp4")
        n = 1
        while os.path.exists(out):
            out = os.path.join(dst, "%s_%02d.mp4" % (stem, n))
            n += 1
        tmp = out + ".tmp"
        shutil.copyfile(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            os.remove(tmp)
            raise OSError("حجم النسخة لا يطابق الملف الأصلي")
        os.replace(tmp, out)
        print("Saved copy to Downloads:", out)
        return out
    except Exception as e:
        print("Local save failed:", repr(e)[:100])
        return None




def set_thumbnail(job, vid):
    try:
        h = _yt_headers()
        thumb_path = make_thumb(job)
        if not os.path.isfile(thumb_path) or os.path.getsize(thumb_path) == 0:
            print("Thumbnail skipped: image file missing or empty")
            return False
        with open(thumb_path, "rb") as f:
            tr = requests.post(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                params={"videoId": vid, "uploadType": "media"},
                headers={**h, "Content-Type": "image/jpeg"},
                data=f.read(), timeout=120)
        if 200 <= tr.status_code < 300:
            print("Thumbnail uploaded:", tr.status_code)
            return True
        print("Thumbnail upload failed:", tr.status_code, getattr(tr, "text", "")[:120])
        return False
    except Exception as e:
        print("Thumbnail skipped:", repr(e)[:100])
        return False


# ---------- إشعار ----------
def local_notify(m):
    try:
        subprocess.run(["termux-notification", "--title", "AutoVideo",
                        "--content", str(m)[:300], "--priority", "high",
                        "--sound", "--vibrate", "500,200,500"], timeout=15)
    except Exception as e:
        print("Local notify failed:", repr(e)[:80])

def notify(m):
    local_notify(redact(m))

# ---------- health ----------
def health_check():
    problems = []
    for k in ("gemini_key", "yt_client_id", "yt_client_secret", "yt_refresh_token"):
        if not CFG.get(k):
            problems.append("config.json missing: " + k)
    for tool in ("ffmpeg", "ffprobe"):
        try:
            subprocess.run([tool, "-version"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20, check=True)
        except Exception:
            problems.append(tool + " not working")
    if CFG.get("tts_engine") == "edge" and not shutil.which("edge-tts"):
        problems.append("edge-tts not found")
    free_gb = shutil.disk_usage(BASE).free / 1e9
    need = CFG.get("min_free_gb", 1.0)
    if free_gb < need:
        problems.append("low disk space: %.2f GB free (need %.1f)" % (free_gb, need))
    if problems:
        raise PermanentError("health check: " + "; ".join(problems))
    for name, url in (("Gemini", "https://generativelanguage.googleapis.com/"),
                      ("YouTube", "https://oauth2.googleapis.com/")):
        try:
            requests.get(url, timeout=20)
        except requests.RequestException as e:
            raise requests.ConnectionError(
                "health check: %s unreachable (%s)" % (name, type(e).__name__))
    print("Health check OK (disk %.1f GB free)" % free_gb)

# ---------- TTS ----------
def _split_vtt(path, max_words=6):
    # يقسم الجمل الطويلة في ملف الترجمة لأجزاء قصيرة بتوقيت متناسب
    import re as _re
    def _t(x):
        h, m, sec = x.strip().replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)
    def _f(v):
        ms = int(round(v * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        sec, ms = divmod(ms, 1000)
        return "%02d:%02d:%02d,%03d" % (h, m, sec, ms)
    raw = open(path, encoding="utf-8").read().replace("\r", "")
    cues = []
    for blk in _re.split(r"\n\s*\n", raw.strip()):
        lines = [l for l in blk.split("\n") if l.strip()]
        k = next((n for n, l in enumerate(lines) if "-->" in l), None)
        if k is None:
            continue
        a, b = lines[k].split("-->")
        text = " ".join(lines[k + 1:]).strip()
        if text:
            cues.append((_t(a), _t(b.strip().split()[0]), text))
    if not cues:
        return
    out = []
    for a, b, text in cues:
        w = text.split()
        groups = [w[x:x + max_words] for x in range(0, len(w), max_words)]
        if len(groups) > 1 and len(groups[-1]) == 1:
            groups[-2] += groups.pop()
        parts = [" ".join(g).strip(" ،,.؛;:!؟?\"“”«»-") for g in groups]
        parts = [p for p in parts if p]
        total = sum(len(p) for p in parts) or 1
        cur = a
        for p in parts:
            end = cur + (b - a) * len(p) / total
            out.append((cur, end, p))
            cur = end
    res = []
    for n, (a, b, p) in enumerate(out, 1):
        res.append("%d\n%s --> %s\n%s\n" % (n, _f(a), _f(b), p))
    open(path, "w", encoding="utf-8").write("\n".join(res))


def make_audio_edge(i, s):
    txt = f"{WORK}/{i}.txt"
    open(txt, "w", encoding="utf-8").write(tts_text(s))
    cmd = ["edge-tts", "--voice", VOICE, "--file", txt,
           "--write-media", f"{WORK}/{i}.mp3",
           "--write-subtitles", f"{WORK}/{i}.vtt"]
    if CFG.get("tts_rate"):
        cmd.append("--rate=" + str(CFG["tts_rate"]))
    if CFG.get("tts_pitch"):
        cmd.append("--pitch=" + str(CFG["tts_pitch"]))
    for attempt in range(1, 5):
        try:
            subprocess.run(cmd, check=True, timeout=300, capture_output=True, text=True)
            if (os.path.exists(f"{WORK}/{i}.mp3") and
                    os.path.getsize(f"{WORK}/{i}.mp3") > 1000):
                break
            raise ValueError("edge-tts produced no audio")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as e:
            print("=== TTS ERROR DETAILS ===")
            print("EXCEPTION:", e)
            if hasattr(e, "stderr") and e.stderr: print("STDERR:", e.stderr)
            if hasattr(e, "stdout") and e.stdout: print("STDOUT:", e.stdout)
            print("=========================")
            print(f"edge-tts scene {i+1} attempt {attempt}/4 failed: {type(e).__name__}")
            if attempt == 4:
                raise
            time.sleep(backoff(attempt - 1, 10, 120))
    vtt = f"{WORK}/{i}.vtt"
    try:
        if os.path.exists(vtt):
            t = open(vtt, encoding="utf-8").read()
            open(vtt, "w", encoding="utf-8").write(strip_tashkeel(t))
    except Exception as e:
        print("VTT clean skipped:", repr(e)[:80])
    try:
        _split_vtt(vtt)
    except Exception as e:
        print("VTT split skipped:", repr(e)[:80])
    # Audio Mastering
    mastered = f"{WORK}/{i}_mastered.mp3"
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", f"{WORK}/{i}.mp3", "-af", "highpass=f=80,lowpass=f=14000,acompressor=threshold=-18dB:ratio=3:attack=10:release=200,loudnorm=I=-16:TP=-1.5:LRA=11", mastered], check=True, timeout=120)
        os.replace(mastered, f"{WORK}/{i}.mp3")
        print("🎙️ Audio mastered for scene", i + 1)
    except Exception as e:
        print("Audio mastering failed, using original:", repr(e)[:80])
        if os.path.exists(mastered): os.remove(mastered)

    print("TTS: edge-tts used for scene", i + 1)

# ---------- تشكيل ----------
_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")

def strip_tashkeel(t):
    return _TASHKEEL.sub("", t)

def basic_clean(t):
    t = re.sub(r"[*#_`~<>\[\]{}|\\]", " ", t)
    t = (t.replace("%", " بالمئة").replace("&", " و ")
         .replace("‏", "").replace("‎", ""))
    t = re.sub(r"\s*[-–—]\s*", "، ", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()

def _norm_words(t):
    t = strip_tashkeel(t)
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return re.findall(r"[\u0621-\u064A]+", t)

def word_recall(orig, new):
    o = [w for w in _norm_words(orig)]
    if not o:
        return 1.0
    n = set(_norm_words(new))
    return sum(1 for w in o if w in n) / len(o)

def tts_text(s):
    return s.get("tts") or basic_clean(s["narration"])

def add_tashkeel(data, mode=None):
    if mode is None:
        if not CFG.get("tashkeel", True):
            return data
        mode = CFG.get("tashkeel_mode", "minimal")
    if mode == "full":
        rule1 = "شكّل كل كلمة تشكيلا كاملا صحيحا بالإعراب الكامل."
    elif mode == "light":
        rule1 = ("شكّل كل كلمة تشكيلا كاملا مع الشدّة، من غير حركات الإعراب "
                 "على أواخر الكلمات (القراءة بالوقف كما يفعل المذيعون).")
    elif mode == "minimal":
        rule1 = ("لا تشكّل النص كله. ضع التشكيل فقط على الكلمات التي قد تُقرأ خطأ "
                 "أو يلتبس معناها (كلمتان من كل عشر كلمات تقريبا على الأكثر)، "
                 "مثل الأسماء النادرة والكلمات المتشابهة في الرسم. "
                 "اترك باقي الكلمات بدون تشكيل تماما.")
    else:
        rule1 = "لا تضع أي تشكيل على الإطلاق. اترك الكلمات العربية بدون حركات."
    if mode in ("none", "minimal"):
        rule5 = ("حافظ على الجمل بطولها الطبيعي ولا تقطّعها. أضف فاصلة أو نقطة "
                 "فقط حيث تلزم وقفة طبيعية، وقسّم فقط الجمل التي تزيد عن ٢٥ كلمة. ")
    else:
        rule5 = ("قسّم الجمل الطويلة إلى جمل قصيرة بفواصل ونقاط في أماكن "
                 "التنفس الطبيعي (الجملة بين ٨ و١٦ كلمة تقريبا). ")
    shk = "" if mode == "none" else " مشكولة"
    prompt = (
        "أنت خبير نطق للنصوص العربية الموجهة لمحركات تحويل النص إلى كلام (TTS). "
        "سأعطيك تعليقا صوتيا مقسما إلى مشاهد. لكل مشهد أعد نسخة مهيأة للنطق وفق القواعد:\n"
        "1) " + rule1 + "\n"
        "2) لا تغيّر الكلمات ولا تضف ولا تحذف أي معلومة. "
        "التغيير الوحيد المسموح: ما في البنود 3 و4 والترقيم.\n"
        "3) اكتب الأرقام والسنوات والنسب والوحدات حروفا عربية" + shk +
        " كما تُنطق (مثال: ١٩٦٩ ← ألف وتسعمائة وتسعة وستون، "
        "٥٠٪ ← خمسون بالمئة، km ← كيلومتر).\n"
        "4) الأسماء الأجنبية والاختصارات اكتبها بحروف عربية" + shk +
        " بنطق قريب جدا من النطق الأصلي (NASA ← ناسا).\n"
        "5) " + rule5 +
        "احتفظ بعلامة الاستفهام في الأسئلة. لا تستخدم أقواسا ولا شرطات "
        "ولا نجوما ولا رموزا ولا إيموجي.\n"
        'أعد JSON فقط بهذا الشكل: {"scenes": [{"tts": "..."}]} '
        'وبنفس عدد المشاهد وبنفس الترتيب.\n\n'
        + json.dumps([x["narration"] for x in data["scenes"]], ensure_ascii=False))
    res = None
    for attempt in range(2):
        try:
            res = gemini(prompt)
            break
        except Exception as e:
            print("Tashkeel attempt %d failed: %s" % (attempt + 1, repr(e)[:80]))
            time.sleep(10)
    try:
        sc = res.get("scenes", []) if isinstance(res, dict) else []
        if len(sc) != len(data["scenes"]):
            print("Tashkeel skipped: bad response shape")
            return data
        ok = 0
        for old, new in zip(data["scenes"], sc):
            t = (new.get("tts") or "").strip() if isinstance(new, dict) else ""
            ratio = word_recall(old["narration"], t) if t else 0
            if t and ratio >= 0.8:
                old["tts"] = t
                ok += 1
            else:
                print("Tashkeel rejected for a scene (similarity %.2f)" % ratio)
        print("Tashkeel: %d/%d scenes" % (ok, len(data["scenes"])))
    except Exception as e:
        print("Tashkeel skipped:", repr(e)[:80])
    return data

# ---------- fact check ----------
def wiki_context(topic):
    m = re.search(r"\(([^)]+)\)", topic)
    en = m.group(1).strip() if m else ""
    ar = re.sub(r"\([^)]*\)", " ", topic).strip()
    out = []
    for lang, q in (("ar", ar), ("en", en or ar)):
        if not q:
            continue
        try:
            r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", params={
                "action": "query", "format": "json", "generator": "search",
                "gsrsearch": q, "gsrlimit": 2,
                "prop": "extracts|info", "exintro": 1, "explaintext": 1,
                "exchars": 1500, "inprop": "url", "redirects": 1},
                headers={"User-Agent": "autovideo/1.0 (personal documentary project)"},
                timeout=30)
            r.raise_for_status()
            pages = sorted((r.json().get("query") or {}).get("pages", {}).values(),
                           key=lambda x: x.get("index", 99))
            for pg in pages:
                txt = (pg.get("extract") or "").strip()
                if len(txt) > 200:
                    out.append({"title": pg.get("title", ""),
                                "url": pg.get("fullurl", ""), "text": txt})
        except Exception as e:
            print("Wikipedia lookup skipped (%s): %s" % (lang, type(e).__name__))
    return out[:3]

def fact_check_v1(data):
    if not CFG.get("fact_check", True):
        return data
    try:
        inp = json.dumps({
            "title": data["title"],
            "description": data.get("description", ""),
            "scenes": [{"narration": x["narration"]} for x in data["scenes"]]},
            ensure_ascii=False)
        res = gemini(
            "أنت مدقق حقائق صارم لفيديوهات معلومات وثائقية. راجع النص التالي: "
            "صحّح أي معلومة خاطئة، وأي رقم أو تاريخ أو اسم غير مؤكد احذفه أو صغه بشكل عام "
            "(مثل: قبل آلاف السنين، نحو، يقدّر العلماء)، ولا تخترع معلومات جديدة. "
            "حافظ على نفس الأسلوب وعدد المشاهد وطول كل مشهد تقريبا، وعلى السؤال في أول مشهد "
            "والسؤال والجملة الختامية في آخر مشهد. "
            "أعد JSON فقط بهذا الشكل: "
            '{"title": "...", "description": "...", "scenes": [{"narration": "..."}], '
            '"changes": ["وصف مختصر لكل تعديل"]}\n\n' + inp)
        sc = res.get("scenes", [])
        if len(sc) != len(data["scenes"]) or not all(x.get("narration") for x in sc):
            print("Fact-check skipped: bad response shape")
            return data
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if res.get("title"):
            data["title"] = res["title"]
        if res.get("description"):
            data["description"] = res["description"]
        ch = res.get("changes", [])
        print("Fact-check: %d change(s)" % len(ch))
        for c in ch[:8]:
            print(" -", str(c)[:120])
    except Exception as e:
        print("Fact-check skipped:", repr(e)[:80])
    return data

def fact_check2(data):
    if not CFG.get("fact_check2", True):
        return data
    try:
        orig = [x["narration"] for x in data["scenes"]]
        inp = json.dumps({"scenes": [{"narration": t} for t in orig]}, ensure_ascii=False)
        refs = wiki_context(data.get("topic", "")) if CFG.get("wiki_check", True) else []
        ref_txt = ""
        if refs:
            ref_txt = ("\nمراجع مستقلة للمقارنة (من ويكيبيديا). إذا تعارض رقم أو تاريخ "
                       "أو اسم في النص مع المرجع فصحّحه حسب المرجع أو عمّمه، "
                       "وما لا يظهر في المرجع ولا تتأكد منه فاجعله تحفظيا. "
                       "لا تضف معلومات جديدة من المرجع إلا للتصحيح:\n"
                       + "\n---\n".join(r["title"] + ": " + r["text"] for r in refs) + "\n\n")
            print("Fact-check2: %d wikipedia reference(s)" % len(refs))
        else:
            print("Fact-check2: no independent reference found")
        res = gemini(
            "أنت مراجع حقائق متشكك لفيديو وثائقي. " + ref_txt +
            "1) استخرج أخطر المعلومات المحددة في النص (أرقام، تواريخ، أسماء، "
            "أسباب مؤكدة، مقارنات، أرقام قياسية). "
            "2) قيّم ثقتك في كل معلومة: high أو medium أو low. "
            "3) أعد كتابة كل مشهد بحيث تبقى معلومات high كما هي، وتُصاغ medium "
            "بصيغة تقريبية أو تحفظية (يُعتقد، نحو، حسب روايات)، وتُحذف معلومات low "
            "أو تُعمّم، دون اختراع أي معلومة جديدة. "
            "حافظ على نفس عدد المشاهد وطول كل مشهد تقريبا والأسلوب "
            "والسؤال في أول مشهد والجملة الختامية في آخر مشهد. "
            'أعد JSON فقط بهذا الشكل: {"scenes": [{"narration": "..."}], '
            '"claims": [{"claim": "...", "confidence": "high|medium|low", '
            '"action": "kept|softened|removed"}]}\n\n' + inp)
        sc = res.get("scenes", [])
        if len(sc) != len(orig) or not all(x.get("narration") for x in sc):
            print("Fact-check2 skipped: bad response shape")
            return data
        if not all(len(n["narration"]) >= 0.6 * len(o) for o, n in zip(orig, sc)):
            print("Fact-check2 skipped: text shrank too much")
            return data
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if refs:
            data["sources"] = [{"title": r["title"], "url": r["url"]}
                               for r in refs if r["url"]]
        cl = res.get("claims", [])
        low = [c for c in cl if str(c.get("confidence", "")).lower() == "low"]
        print("Fact-check2: %d claims, %d low" % (len(cl), len(low)))
        for c in cl[:10]:
            print(" -", str(c.get("confidence")), str(c.get("action")),
                  str(c.get("claim"))[:90])
    except Exception as e:
        print("Fact-check2 skipped:", repr(e)[:80])
    return data

def fact_check(data):
    data = fact_check_v1(data)
    return fact_check2(data)

# ---------- thumbnail ----------
def _thumb_split(job):
    """thumb_text -> (سطر أصفر، جملة خضراء) — للتصميم الاحتياطي."""
    raw = job.get("thumb_text") or job.get("title") or job.get("topic", "")
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(raw))
    t = re.sub(r"[:|\-–—،,.!؟?\"']", " ", t)
    w = t.split()[:7] or str(job.get("topic", "")).split()[:5]
    if len(w) >= 4:
        return " ".join(w[:-2]), " ".join(w[-2:])
    if len(w) == 3:
        return " ".join(w[:2]), w[2]
    if len(w) == 2:
        return w[0], w[1]
    return (w[0] if w else "فيديو جديد"), "شاهد الآن"


def _thumb_scene_frames(n=4):
    """لقطات من مشاهد الفيديو الحالية (صور أو فيديو) — للتصميم الاحتياطي."""
    cands = []
    for i in range(0, 80):
        jp, vp = f"{WORK}/{i}.jpg", f"{WORK}/{i}.mp4"
        if os.path.exists(jp) and os.path.getsize(jp) > 2000:
            cands.append(("img", jp))
        elif os.path.exists(vp):
            cands.append(("vid", vp))
    if not cands:
        return []
    if len(cands) > n:
        step = (len(cands) - 1) / (n - 1)
        cands = [cands[round(k * step)] for k in range(n)]
    frames = []
    for k, (kind, path) in enumerate(cands):
        if kind == "img":
            frames.append(path)
            continue
        fr = f"{WORK}/thumb_fr{k}.jpg"
        for ss in ("1", "0"):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-ss", ss,
                            "-i", path, "-frames:v", "1", "-q:v", "2", fr])
            if os.path.exists(fr) and os.path.getsize(fr) > 2000:
                frames.append(fr)
                break
    return frames


def _make_thumb_pro(job, platform="youtube", out_path=None):
    """تصميم احتياطي (بانل + صناديق + شريط فيلم) لو توليد الصورة فشل."""
    import thumb_pro
    out = out_path or (f"{WORK}/thumb.jpg" if platform == "youtube" else f"{WORK}/thumb_fb.jpg")
    title, hook = _thumb_split(job)
    frames = _thumb_scene_frames()
    scene = None
    for c in (f"{WORK}/thumb_bg.jpg", f"{WORK}/0.jpg"):
        if os.path.exists(c) and os.path.getsize(c) > 5000:
            scene = c
            break
    if scene is None and frames:
        scene = frames[0]
    thumb_pro.make_thumbnail(title, hook, None, out, frames=frames,
                             platform=platform, owl_scene=scene)
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("thumb_pro produced no file")
    return out


def _thumb_outfit(text):
    t = str(text or "").lower()
    table = [
        (("space", "planet", "galaxy", "astronaut", "moon", "mars", "فضاء", "كوكب", "نجوم", "مجرة", "القمر", "المريخ"),
         "wearing a white astronaut suit with the helmet held in one hand"),
        (("history", "ancient", "pharaoh", "empire", "medieval", "تاريخ", "فرعون", "حضارة", "حرب", "قديم", "إمبراطورية"),
         "wearing a brown vintage jacket and an old explorer hat"),
        (("science", "experiment", "chemistry", "physics", "biology", "laboratory", "علم", "تجرب", "كيمياء", "فيزياء", "مختبر"),
         "wearing a white lab coat and safety goggles"),
        (("sport", "football", "soccer", "olympic", "athlete", "رياضة", "كرة", "لاعب", "أولمبي"),
         "wearing a sporty red jersey and a headband"),
        (("cooking", "recipe", "kitchen", "chef", "cuisine", "طبخ", "وصفة", "مطبخ", "طعام", "أكلة"),
         "wearing a chef hat and a white apron"),
    ]
    for keys, outfit in table:
        if any(k in t for k in keys):
            return outfit
    return "wearing a blue short-sleeve shirt and a small beige safari hat"


def _thumb_meta(job):
    """(لبس البومة، العنصر الرئيسي) لأي موضوع: Gemini أولاً، وجدول الكلمات احتياطي."""
    import hashlib, json
    topic = str(job.get("topic") or "")
    en = str(job.get("topic_en") or "").strip()
    if not en:
        m = re.search(r"\(([^)]+)\)", topic)
        en = m.group(1).strip() if m else topic
    title = str(job.get("title") or "")
    key = hashlib.md5(("v4|" + topic + "|" + en + "|" + title).encode("utf-8")).hexdigest()
    mf = f"{WORK}/thumb_art_meta.json"
    try:
        with open(mf, encoding="utf-8") as f:
            c = json.load(f)
        if c.get("key") == key and c.get("outfit") and c.get("subject"):
            return c["outfit"], c["subject"]
    except Exception:
        pass
    outfit, subject = _thumb_outfit(" ".join([topic, en, title])), en
    try:
        ask = ("You design YouTube thumbnails for a cartoon owl mascot. Video topic: "
               + topic + " | " + en + " | " + title + ". "
               'Reply with JSON only: {"outfit": "...", "subject": "..."}. '
               '"outfit": ONE short English phrase starting with "wearing" that describes clothes and '
               "accessories fitting this topic, for example: wearing a white lab coat and safety goggles. "
               "Clothes and accessories only, never change the face. "
               '"subject": ONE English sentence describing a large, detailed, eye-catching 3D main object '
               "or scene that represents the topic, with glowing effects. "
               "No text, no logos, no brand names, no real people.")
        r = gemini(ask)
        if isinstance(r, str):
            r = json.loads(re.search(r"\{.*\}", r, re.S).group(0))
        if isinstance(r, dict):
            o = str(r.get("outfit") or "").strip()
            sj = str(r.get("subject") or "").strip()
            if o and not o.lower().startswith("wearing"):
                o = "wearing " + o
            if 8 <= len(o) <= 160 and 8 <= len(sj) <= 300:
                outfit, subject = o, sj
    except Exception as e:
        print("thumb meta via Gemini skipped:", repr(e)[:80])
    try:
        with open(mf, "w", encoding="utf-8") as f:
            json.dump({"key": key, "outfit": outfit, "subject": subject}, f, ensure_ascii=False)
    except Exception:
        pass
    return outfit, subject


def _is_quran_job(job):
    """True لو الفيديو قرآن/تلاوة (عشان الغلاف يطلع من غير البومة)."""
    try:
        blob = " ".join(str(job.get(k) or "") for k in ("topic", "title", "thumb_text", "kind", "type", "category"))
        blob = strip_tashkeel(blob).lower()
    except Exception:
        return False
    return any(w in blob for w in ("سورة", "القرآن", "قرآن", "القران", "تلاوة", "quran"))


def _quran_thumb_prompt(job):
    return (
        "Create a professional YouTube thumbnail background art, 16:9 landscape, ultra high quality 3D render, Pixar-style. "
        "SUBJECT: a large, detailed, glowing open Quran on an ornate golden wooden stand (rehal), placed on the LEFT-CENTER, "
        "with soft divine light rays coming from it. On the RIGHT side: golden glowing Islamic lanterns, a crescent moon "
        "and elegant geometric patterns to balance the composition. "
        "NO characters at all: no people, no animals, no owl, no faces, no hands. "
        "Background: vibrant gradient from bright yellow at the top to hot pink and purple at the bottom, "
        "soft glowing light rays, sparkles and blurred bokeh. "
        "Keep the top 30 percent of the image relatively clean and uncluttered so a title can be added there later. "
        "STYLE: Pixar-style 3D, sharp details, cinematic lighting, high contrast, saturated colors. "
        "ABSOLUTELY NO text, no letters, no numbers, no typography, no logo, no watermark."
    )


def _thumb_art_prompt(job):
    if _is_quran_job(job):
        return _quran_thumb_prompt(job)
    outfit, subject = _thumb_meta(job)
    return (
        "Create a professional YouTube thumbnail background art, 16:9 landscape, ultra high quality 3D render, Pixar-style. "
        "MAIN CHARACTER - FIXED CHANNEL IDENTITY, DO NOT CHANGE: a cute 3D cartoon owl, same face in every video. "
        "Big round head, huge expressive round eyes with black pupils, small orange beak, light beige face and belly, "
        "brown feathers on head and wings, wearing black round glasses, friendly smart expression, looking at camera. "
        "Use the supplied owl reference image as the identity reference. "
        "This owl is the fixed mascot of the channel, never change its face, eyes, beak or body shape. "
        "Only change its clothes and accessories according to the video topic. "
        "In this image the owl is " + outfit + ". "
        "SCENE: the owl stands on the RIGHT side, slightly tilted, pointing with one wing toward the left. "
        "On the LEFT side: a large, detailed, eye-catching 3D main subject that represents the video topic: " + subject + ". "
        "Background: vibrant gradient from bright yellow at the top to hot pink and purple at the bottom, "
        "soft glowing light rays, sparkles and blurred bokeh, lively and energetic. "
        "Keep the top 30 percent of the image relatively clean and uncluttered so a title can be added there later. "
        "STYLE: Pixar-style 3D, sharp details, cinematic lighting, high contrast, saturated colors, designed to get clicks. "
        "ABSOLUTELY NO text, no letters, no numbers, no typography, no logo, no watermark. "
        "Keep the owl character exactly the same as the channel mascot, only change clothes and scene according to the video topic."
    )


def _gen_thumb_art(job):
    """يولّد صورة الثمبنيل (مرة واحدة لكل فيديو) ويرجع مسارها أو None."""
    import hashlib
    prompt = _thumb_art_prompt(job)
    key = hashlib.md5(prompt.encode("utf-8")).hexdigest()
    art, kf = f"{WORK}/thumb_art.jpg", f"{WORK}/thumb_art.key"
    try:
        if os.path.exists(art) and os.path.getsize(art) > 5000 and open(kf).read().strip() == key:
            return art
    except Exception:
        pass
    for p in (art, kf):
        try:
            os.remove(p)
        except OSError:
            pass
    if _cf_image(prompt, art, use_owl_reference=not _is_quran_job(job)) and os.path.exists(art) and os.path.getsize(art) > 5000:
        with open(kf, "w") as f:
            f.write(key)
        return art
    return None


def _thumb_title(job):
    tt = str(job.get("thumb_text") or "").strip()
    raw = tt if len(tt.split()) >= 3 else (job.get("title") or tt or job.get("topic", ""))
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(raw))
    t = re.sub(r"[:|\-–—،,.\"'«»]", " ", t)
    return " ".join(t.split()[:9]) or str(job.get("topic", ""))


def _make_thumb_art(job, platform="youtube", out_path=None):
    import thumb_pro
    art = _gen_thumb_art(job)
    if not art:
        raise RuntimeError("thumb art generation failed")
    out = out_path or (f"{WORK}/thumb.jpg" if platform == "youtube" else f"{WORK}/thumb_fb.jpg")
    thumb_pro.art_thumbnail(art, _thumb_title(job), out, platform=platform)
    if not os.path.isfile(out) or os.path.getsize(out) == 0:
        raise RuntimeError("thumb_pro produced no file")
    return out


def make_thumb_fb(job):
    """صورة فيسبوك (1200x630). بترجع None لو فشلت."""
    for fn in (_make_thumb_art, _make_thumb_pro):
        try:
            return fn(job, platform="facebook")
        except Exception as e:
            print("FB thumb step failed:", repr(e)[:100])
    return None


def make_thumb(job):
    for fn in (_make_thumb_art, _make_thumb_pro):
        try:
            return fn(job, platform="youtube")
        except Exception as e:
            print("Thumb step failed, trying next:", repr(e)[:100])
    try:
        return _make_thumb_new(job)
    except Exception as e:
        print("Thumb new failed, using old:", repr(e)[:100])
        return _make_thumb_simple(job)

def _thumb_font_path():
    import glob
    c = [os.path.join(BASE, "font.ttf")]
    c += sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    c += _win_fonts()
    return next(f for f in c if os.path.exists(f))


def _thumb_bg():
    bg = f"{WORK}/thumb_bg.jpg"
    if os.path.exists(bg) and os.path.getsize(bg) > 5000:
        return bg
    j0 = f"{WORK}/0.jpg"
    if os.path.exists(j0):
        return j0
    for i in range(0, 60):   # أول مشهد ستوك: ناخد فريم منه
        vp = f"{WORK}/{i}.mp4"
        if os.path.exists(vp):
            fr = f"{WORK}/thumb_frame.jpg"
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-ss", "1",
                            "-i", vp, "-frames:v", "1", "-q:v", "2", fr], check=True)
            if os.path.exists(fr):
                return fr
    raise FileNotFoundError("no background for thumbnail")



def _make_thumb_new(job, bg_path=None, out_path=None):
    from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter
    import arabic_reshaper
    from bidi.algorithm import get_display
    import colorsys
    import math

    src = bg_path or _thumb_bg()
    out = out_path or f"{WORK}/thumb.jpg"
    fp = _thumb_font_path()
    LB = getattr(getattr(ImageFont, "Layout", None), "BASIC", 0)

    def font(size):
        return ImageFont.truetype(fp, size, layout_engine=LB)

    def disp(value):
        return get_display(arabic_reshaper.reshape(str(value or "")))

    def rainbow(t):
        # تدرج دافئ: أحمر ثم برتقالي ثم أصفر مع لمسات ذهبية
        stops = [
            (255, 35, 25),
            (255, 75, 15),
            (255, 125, 10),
            (255, 185, 15),
            (255, 235, 45),
            (255, 195, 25),
            (255, 105, 15),
        ]
        pos = max(0.0, min(1.0, t)) * (len(stops) - 1)
        idx = min(len(stops) - 2, int(pos))
        frac = pos - idx
        return tuple(
            int(stops[idx][c] * (1-frac) + stops[idx+1][c] * frac)
            for c in range(3)
        )

    img = Image.open(src).convert("RGB").resize((VW, VH))
    # تحسين الألوان والتباين
    img = ImageEnhance.Contrast(img).enhance(1.3)
    img = ImageEnhance.Color(img).enhance(1.4)
    img = ImageEnhance.Sharpness(img).enhance(1.2)
    img = img.convert("RGBA")

    # تظليل علوي وسفلي ناعم
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(190):
        alpha = int(125 * (1 - y / 190))
        sd.line((0, y, VW, y), fill=(0, 0, 0, alpha))
    sd.rectangle((0, 525, VW, VH), fill=(0, 0, 0, 105))
    img = Image.alpha_composite(img, shade)

    # العنوان: تشكيل الجملة كاملة أولاً حتى لا تنفصل الحروف العربية
    raw = job.get("thumb_text") or job.get("title") or job.get("topic", "")
    title = re.sub(r"[\(\[].*?[\)\]]", " ", str(raw))
    title = re.sub(r"[:|\-–—،,.!؟?\"']", " ", title)
    title = " ".join(title.split()[:7]) or str(job.get("topic", ""))
    visual = disp(title)

    title_font = None
    title_width = 0
    for size in (70, 64, 58, 54, 50, 46, 42):
        f = font(size)
        test = Image.new("L", (1400, 180), 0)
        td = ImageDraw.Draw(test)
        box = td.textbbox((700, 90), visual, font=f, anchor="mm",
                          stroke_width=3)
        width = box[2] - box[0]
        if width <= 1120:
            title_font, title_width = f, width
            break

    if title_font:
        mask = Image.new("L", (1400, 180), 0)
        md = ImageDraw.Draw(mask)
        md.text((700, 90), visual, font=title_font, fill=255,
                anchor="mm", stroke_width=4, stroke_fill=255)
        bbox = mask.getbbox()
        if bbox:
            mask = mask.crop(bbox)
            tw, th = mask.size

            # حد أسود واضح وظل ناعم
            outline_mask = mask.filter(ImageFilter.MaxFilter(13))
            outline_layer = Image.new("RGBA", (tw, th), (190, 15, 20, 0))
            outline_layer.putalpha(outline_mask)
            shadow = Image.new("RGBA", (tw, th), (0, 0, 0, 200))
            shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(15)))
            curved = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
            center_x = tw / 2
            half = max(1, tw / 2)
            top_y = 8
            arch = 112

            # تدرج طيف RGB على الجملة كلها، دون تقسيم الحروف
            gradient = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            gp = gradient.load()
            mp = mask.load()
            for x in range(tw):
                for y in range(th):
                    alpha = mp[x, y]
                    if alpha:
                        gp[x, y] = (255, 205, 45, alpha)

            # ثني أعمدة الصورة بعد رسم الجملة كاملة؛ اتصال الحروف محفوظ
            for x in range(tw):
                offset = int(arch * ((x - center_x) / half) ** 2)
                col_shadow = shadow.crop((x, 0, x + 1, th))
                col_outline = outline_layer.crop((x, 0, x + 1, th))
                col_text = gradient.crop((x, 0, x + 1, th))
                pos = (int((VW-tw)/2)+x, top_y+offset)
                curved.alpha_composite(col_shadow, (pos[0], pos[1]+4))
                curved.alpha_composite(col_outline, pos)
                curved.alpha_composite(col_text, pos)

            img = Image.alpha_composite(img, curved)

    dr = ImageDraw.Draw(img)

    # وصف الفيديو: شريط عريض في منتصف الصورة أفقيًا
    description = re.sub(r"\s+", " ", str(job.get("description") or "")).strip()
    if not description:
        description = str(job.get("topic") or "")
    description = description[:165]

    desc_font = font(32)
    logical_words = description.split()
    lines = []
    current = ""
    desc_center = VW // 2
    desc_width = 1040

    for word in logical_words:
        candidate = (current + " " + word).strip()
        if current and dr.textlength(disp(candidate), font=desc_font) > desc_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)

    if len(lines) > 3:
        lines = lines[:3]
        lines[-1] = lines[-1].rstrip("،؛,.") + "…"

    banner_w = 1120
    banner_h = 180
    banner_x = (VW - banner_w) // 2
    banner_y = 510

    banner = Image.new("RGBA", (banner_w, banner_h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(banner)
    bd.rounded_rectangle(
        (0, 0, banner_w-1, banner_h-1), radius=28,
        fill=(5, 8, 17, 140),
        outline=(235, 183, 75, 235), width=3
    )
    img.alpha_composite(banner, (banner_x, banner_y))
    dr = ImageDraw.Draw(img)

    line_gap = 43
    total_h = len(lines) * line_gap
    first_y = banner_y + banner_h // 2 - total_h // 2 + line_gap // 2

    for index, line in enumerate(lines):
        shown = disp(line)
        y = first_y + index * line_gap
        # ظل خفيف وحد داكن حول النص
        dr.text(
            (desc_center, y+3), shown, font=desc_font,
            fill=(0, 0, 0), anchor="mm"
        )
        dr.text(
            (desc_center, y), shown, font=desc_font,
            fill=(45, 31, 12), anchor="mm",
            stroke_width=2, stroke_fill=(45, 31, 12)
        )

        # تدرج أحمر ثم برتقالي ثم أصفر داخل الحروف
        mask = Image.new("L", img.size, 0)
        md = ImageDraw.Draw(mask)
        md.text((desc_center, y), shown, font=desc_font, fill=255, anchor="mm")

        stops = [(255, 35, 35), (255, 125, 20), (255, 220, 30)]
        pixels = []
        for x in range(VW):
            t = x / max(1, VW - 1)
            if t < 0.5:
                a, b, f = stops[0], stops[1], t * 2
            else:
                a, b, f = stops[1], stops[2], (t - 0.5) * 2
            pixels.append(tuple(int(a[c] + (b[c] - a[c]) * f) for c in range(3)))

        gradient = Image.new("RGB", (VW, 1))
        gradient.putdata(pixels)
        layer = gradient.resize(img.size).convert("RGBA")
        layer.putalpha(mask)
        img.alpha_composite(layer)

    # حفظ الصورة النهائية دون لوحة التواصل الاجتماعي
    img.convert("RGB").save(out, "JPEG", quality=93)
    return out


def _make_thumb_simple(job):
    return f"{WORK}/0.jpg"

# ---------- main ----------
def stage(name):
    print("== STAGE:", name)
    return time.time()

def stage_end(name, t0):
    print("== STAGE DONE: %s (%.0fs)" % (name, time.time() - t0))

def _parallel_scene_phase(job, phase_name, func, max_workers, st, save_fn):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    total = len(job["scenes"])
    todo = [i for i, sc in enumerate(job["scenes"]) if not sc.get(phase_name)]
    if not todo:
        return 0
    print("== STAGE: %s scene %d/%d (parallel x%d)" % (phase_name, todo[0]+1, total, max_workers))
    t0 = time.time()
    done_count = 0
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            futures = {ex.submit(func, i): i for i in todo}
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    fut.result()
                    job["scenes"][i][phase_name] = True
                    done_count += 1
                    save_fn(st)
                    print("== STAGE DONE: %s scene %d/%d (%ds)" % (phase_name, i+1, total, int(time.time()-t0)))
                except Exception as e:
                    print("  FAIL %s scene %d: %r" % (phase_name, i+1, e)[:200])
    except Exception as e:
        print("Parallel phase %s failed: %r" % (phase_name, e)[:150])
    return done_count


def main():
    st = load()
    t0 = stage("health")
    health_check()
    stage_end("health", t0)

    # Retry only deferred Drive cleanup; never re-publish here.
    current = st.get("job")
    if current and current.get("drive_cleanup_pending"):
        ig_cleanup_pending(current, st, CFG, save_callback=save)

    # لو History أو thumbnail متأخرين لمهمة مكتملة، عالجهم دون إعادة رفع الفيديو.
    current = st.get("job")
    if current and current.get("uploaded") and current.get("thumb_pending") and current.get("video_id"):
        current["thumb_done"] = bool(set_thumbnail(current, current["video_id"]))
        current["thumb_pending"] = not current["thumb_done"]
        save(st)
    if current and current.get("uploaded") and current.get("history_pending"):
        if current.get("hist_id") is None:
            current["hist_id"] = int(time.time() * 1000)
        save(st)
        if hist_add(current):
            save(st)
        else:
            save(st)
            raise PermanentError("History لم يُحفظ؛ تم الاحتفاظ بالمهمة ومنع إنشاء مهمة جديدة")
    if not st.get("job") or (st["job"].get("uploaded") and not st["job"].get("history_pending")):
        t0 = stage("new_job")
        new_job(st)
        stage_end("new_job", t0)

    job = st["job"]
    JOB_STYLE["v"] = job.get("style")
    JOB_STYLE["topic_en"] = job.get("topic_en", "")
    # طابق state.json مع الملفات اللي فعلاً على الجهاز قبل أي مرحلة.
    # بيشتغل بس لما الفيديو النهائي لسه ما اتعملش: لو موجود وسليم، التشغيل ده
    # محتاج يرفع بس، وأي تصليح لعلامات المشاهد هيكسر فحص الاكتمال اللي جاي.
    _final_path = os.path.join(WORK, "final.mp4")
    if not (job.get("final") and os.path.isfile(_final_path)):
        try:
            _fixed = reconcile(job, WORK, _final_path)
            if _fixed:
                print("state fixed before build: %d" % _fixed)
                save(st)
        except Exception as _re:
            print("state reconcile skipped:", repr(_re)[:120])
    required = _delivery_policy(job)
    save(st)
    print("Topic:", job.get("topic", ""))

    if not job.get("notified_start"):
        local_notify("بدأ العمل: " + str(job.get("topic", "")))
        job["notified_start"] = True
        save(st)

    # Parallel phases for speed
    _parallel_scene_phase(job, "image", lambda i: make_image(i, job["scenes"][i]), 4, st, save)
    _parallel_scene_phase(job, "audio", lambda i: make_audio_edge(i, job["scenes"][i]), 3, st, save)
    _parallel_scene_phase(job, "clip", make_clip, 2, st, save)
    print("All scenes processed")
    # strict check: every scene needs image + audio + clip before concat
    _missing = []
    for _i, _sc in enumerate(job["scenes"]):
        for _ext, _key in (("jpg", "image"), ("mp3", "audio"), ("mp4", "clip")):
            if not _sc.get(_key) or not os.path.isfile("%s/%d.%s" % (WORK, _i, _ext)):
                _missing.append("%d:%s" % (_i + 1, _key))
    if _missing:
        print("scenes incomplete before concat:", ",".join(_missing))
        raise RuntimeError("scenes incomplete: " + ",".join(_missing))

    final = os.path.join(WORK, "final.mp4")
    if not job.get("final") or not os.path.isfile(final):
        t0 = stage("concat")
        concat(job)
        check_video(final, job)
        job["final"] = True
        save(st)
        stage_end("concat", t0)
    check_video(final)

    # الحفظ المحلي مستقل عن الرفع، ولا يُسجل نجاحه إلا بعد النسخ الفعلي.
    if job.get("save_local_required") and not job.get("saved_file"):
        job["saved_file"] = _save_local(final, "video")
        save(st)

    if CFG.get("hold_before_upload"):
        print("HOLD: stopping before upload for manual review")
        raise PermanentError("hold_before_upload")
    # YouTube
    try:
        resolve_uncertain(job, st, save, {
            "yt": lambda: _find_uploaded(_yt_headers(), job["title"])})
    except Exception as _e:
        print("resolve_uncertain skipped:", repr(_e)[:120])
    if required.get("yt") and not job.get("video_id"):
        if job.get("yt_upload_uncertain"):
            print("YouTube upload remains uncertain; automatic retry blocked")
        else:
            t0 = stage("youtube upload")
            try:
                upload(job, final, st)
            except (QuotaStop, PermanentError):
                raise
            except Exception as _e:
                print("YouTube upload failed, continuing:", repr(_e)[:150])
            save(st)
            stage_end("youtube upload", t0)
    elif not required.get("yt"):
        print("YouTube not required for this job")

    # Facebook مستقل تمامًا عن نتيجة YouTube.
    if required.get("fb") and not job.get("fb_video_id"):
        if job.get("fb_upload_uncertain"):
            print("Facebook upload remains uncertain; automatic retry blocked")
        else:
            t0 = stage("facebook upload")
            try:
                upload_facebook(job, final, st)
            except (QuotaStop, PermanentError):
                raise
            except Exception as _e:
                print("Facebook upload failed, continuing:", repr(_e)[:150])
            save(st)
            stage_end("facebook upload", t0)
    elif not required.get("fb"):
        print("Facebook not required for this job")

    # TikTok Inbox Upload يستخدم نفس final.mp4؛ لا يتم إنشاء ملف رأسي.
    if required.get("tt") and not job.get("tiktok_done"):
        if job.get("tiktok_upload_uncertain"):
            print("TikTok upload remains uncertain; automatic retry blocked")
        else:
            t0 = stage("tiktok inbox upload")
            upload_tiktok(job, final, st)
            save(st)
            stage_end("tiktok inbox upload", t0)
    elif not required.get("tt"):
        print("TikTok not required for this job")

    # Instagram Reels: one publish request only; uploader persists uncertainty.
    if required.get("ig") and not job.get("ig_media_id"):
        if job.get("ig_publish_uncertain"):
            print("Instagram delivery remains uncertain; automatic retry blocked")
        else:
            t0 = stage("instagram reels upload")
            job["ig_upload_uncertain"] = False
            _ig_deliver(job, required, final, st)
            stage_end("instagram reels upload", t0)
    elif not required.get("ig"):
        print("Instagram not required for this job")


    # الصورة المصغرة مستقلة، وفشلها لا يعيد رفع الفيديو.
    if job.get("video_id") and not job.get("thumb_done"):
        job["thumb_pending"] = True
        save(st)
        job["thumb_done"] = bool(set_thumbnail(job, job["video_id"]))
        job["thumb_pending"] = not job["thumb_done"]
        save(st)

    local_ok = (not job.get("save_local_required") or bool(job.get("saved_file")))
    platforms_ok = _platform_complete(job, required)
    uncertain = _has_uncertain_upload(job)

    if not local_ok or not platforms_ok or uncertain:
        job["uploaded"] = False
        job["history_pending"] = False
        save(st)
        print("RESULT: INCOMPLETE",
              "local_ok=", local_ok,
              "platforms_ok=", platforms_ok,
              "uncertain=", uncertain)
        notify("⏸ المهمة غير مكتملة؛ لم يتم تكرار أي منصة ناجحة. راجع حالات الرفع غير المؤكدة قبل إعادة المحاولة.")
        return

    # احفظ علامة pending ومعرّفًا ثابتًا قبل كتابة History.
    job["hist_id"] = job.get("hist_id") or int(time.time() * 1000)
    job["uploaded"] = True
    job["history_pending"] = True
    save(st)
    if not hist_add(job):
        save(st)
        raise PermanentError("فشل حفظ History؛ المهمة محفوظة ولن يبدأ فيديو جديد")
    save(st)

    # لا نحذف work إلا بعد اكتمال التسليم وHistory.
    try:
        wipe_work()
    except Exception as e:
        print("Work cleanup deferred:", repr(e)[:120])

    print("RESULT: SUCCESS",
          "yt=" + str(job.get("video_id") or "skip"),
          "fb=" + str(job.get("fb_video_id") or "skip"),
          "tt=" + str(bool(job.get("tiktok_done"))),
          "ig=" + str(job.get("ig_media_id") or "skip"))
    if job.get("video_id"):
        notify("✅ اكتملت المنصات المطلوبة (YouTube Private عند تفعيله)\n" +
               str(job.get("title", "")) +
               "\nhttps://youtu.be/" + str(job.get("video_id")))
    else:
        notify("✅ اكتملت المهمة المطلوبة\n" + str(job.get("title", "")))


# ---------- error helpers ----------
def _where(e):
    import traceback
    fr = traceback.extract_tb(e.__traceback__)[-1]
    return os.path.basename(fr.filename) + ":" + str(fr.lineno) + " in " + str(fr.name)

def is_transient(e):
    if isinstance(e, GeminiTransientError):
        return True
    if isinstance(e, (requests.RequestException, subprocess.TimeoutExpired,
                      json.JSONDecodeError)):
        if (isinstance(e, requests.HTTPError) and e.response is not None
                and 400 <= e.response.status_code < 500
                and e.response.status_code not in (408, 425, 429)):
            return False
        return True
    if isinstance(e, subprocess.CalledProcessError):
        return True
    return isinstance(e, OSError)

def run_with_retry():
    max_try = CFG.get("max_retries", 8)
    for attempt in range(max_try):
        try:
            main()
            return 0
        except QuotaStop as e:
            print("RESULT: STOPPED (quota):", e,
                  "- progress saved, will resume next run")
            notify("⏸ التشغيل وقف: " + str(e) + " - التقدم محفوظ.")
            return 2
        except PermanentError as e:
            print("RESULT: FAILED (permanent):", e, "at", _where(e))
            notify("❌ فشل دائم: " + str(e) + " (" + _where(e) + ")")
            return 1
        except Exception as e:
            where = _where(e)
            if not is_transient(e):
                print("RESULT: FAILED (non-retryable):", type(e).__name__,
                      str(e)[:200], "at", where)
                notify("❌ السكريبت وقف بخطأ: " + type(e).__name__ +
                       " (" + where + ") - التقدم محفوظ.")
                return 1
            wait = backoff(attempt, 30, 600)
            print(f"Transient error {type(e).__name__} at {where} "
                  f"(attempt {attempt+1}/{max_try}): "
                  f"{str(e)[:150]} - retry in {wait}s")
            time.sleep(wait)
    print("RESULT: FAILED after %d attempts" % max_try)
    notify("❌ فشل بعد %d محاولات - التقدم محفوظ وسيُستأنف في التشغيل القادم." % max_try)
    return 1

# ---------- entry ----------
if __name__ == "__main__":
    import fcntl
    _lk = open(os.path.join(BASE, ".lock"), "a+")
    try:
        fcntl.flock(_lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Another run is active, exiting")
        sys.exit(0)
    _lk.seek(0)
    _lk.truncate()
    _lk.write(str(os.getpid()))
    _lk.flush()
    _t = time.time()
    print("##### RUN START")
    _rc = run_with_retry()
    print("##### RUN END rc=%d total=%.0fs" % (_rc, time.time() - _t))
    sys.exit(_rc)
