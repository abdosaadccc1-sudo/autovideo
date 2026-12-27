"""محتوى كاروسيل الشرح: آية من القرآن + تفسيرها الميسّر.

المصادر (مسجّلة هنا مرة واحدة، ومفيش نص ديني بيتألّف في الملف ده):

- نص الآية: نفس ملف Tanzil العثماني اللي `autovideo/script/corpus.py` بيتحقق
  منه ببصمة sha256. ملف مش مطابق للبصمة = مفيش نص = مفيش بناء (fail-closed).
- التفسير: «التفسير الميسّر» من Quran.com API، المورد 16 (`ar-tafsir-muyassar`).
  بيتسحب مرة واحدة بأمر `--fetch` وبيتخزن في `autovideo/data/tafsir_muyassar.json`
  ببصمة sha256 مثبتة تحت (`TAFSIR_SHA256`). وقت البناء مفيش أي نداء شبكة:
  الملف اللي بصمته مش مطابقة = تفسير غير موثوق = البناء بيقف.

الترتيب: غلاف باسم الحساب، شريحة الآية، ٢-٣ شرائح تفسير، شريحة ختام.
"""
import glob
import hashlib
import json
import os
import re
import sys
import urllib.request

from autovideo.errors import PermanentError

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "data")
TAFSIR_FILE = os.path.join(_DATA, "tafsir_muyassar.json")

# بصمة ملف التفسير. تتغير بس بأمر --fetch، واللي بيتكتب هنا هو اللي بيتقبل.
TAFSIR_SHA256 = "c4b9cf6519e123513151f69ee618687745d219760ab31e2c18e1f279815e0eb2"

TAFSIR_API = "https://api.quran.com/api/v4/tafsirs/16/by_ayah/{key}"
TAFSIR_SOURCE = "التفسير الميسّر - Quran.com API، المورد 16 (ar-tafsir-muyassar)"
PHOTO_MIN_DISTANCE = 18

USER_AGENT = "autovideo-carousel/1.0 (+https://github.com/abdosaadccc1-sudo/autovideo)"

# آيات أقل شيوعًا من اللي الناس بتشوفها كل يوم. كلها لازم تكون في ملف
# التفسير المثبت، وإلا build بيرمي PermanentError (fail-closed).
PICK_KEYS = ["13:11", "57:20", "2:216", "4:58", "65:3", "103:1", "16:97", "13:28"]


def default_verse(today=None):
    """آية اليوم: دوران ثابت على PICK_KEYS بتاريخ اليوم (مفيش حالة محفوظة)."""
    import datetime
    d = today or datetime.date.today()
    return PICK_KEYS[d.toordinal() % len(PICK_KEYS)]


def _read(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError as e:
        return None if e.errno else None


def load(path=None):
    """(التفسير، سبب الرفض). التفسير {} لو الملف مش موثوق."""
    path = path or TAFSIR_FILE
    raw = _read(path)
    if raw is None:
        return {}, "ملف التفسير مش موجود (%s)" % path
    digest = hashlib.sha256(raw).hexdigest()
    if TAFSIR_SHA256 and digest != TAFSIR_SHA256:
        return {}, ("بصمة التفسير مش مطابقة: المثبتة %s... والملف %s..."
                    % (TAFSIR_SHA256[:12], digest[:12]))
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        return {}, "ملف التفسير مش JSON سليم: %s" % e
    verses = data.get("tafsir") if isinstance(data, dict) else None
    if not isinstance(verses, dict):
        return {}, "ملف التفسير مفيهوش خريطة tafsir"
    return verses, ""


def tafsir_for(key, path=None):
    """تفسير آية واحدة. بيرمي PermanentError لو مش موثوق أو مش موجود."""
    verses, why = load(path)
    if why:
        raise PermanentError("التفسير مش موثوق: %s" % why)
    text = clean(verses.get(key))
    if not text:
        raise PermanentError("مفيش تفسير محفوظ للآية %s - شغّل --fetch الأول" % key)
    return text


def verse(key):
    """نص الآية من النص العثماني المتحقق منه.

    في CI مفيش كاش على الجهاز ولا نسخة جوه الحزمة، فبننزّل النص المثبت من
    Tanzil مرة واحدة (بالبصمة المسجّلة) بدل ما البناء يفشل. التحميل بيفشل
    مقفول لو البصمة اختلفت.
    """
    from autovideo.script import corpus
    text = (corpus.load_quran() or {}).get(key, "").strip()
    if not text:
        try:
            corpus.fetch()
            corpus.reset_cache()
        except Exception as e:                      # شبكة/بصمة - البناء يقف
            raise PermanentError("الآية %s مش متاحة والنص العثماني مش اتحمّل: %r"
                                 % (key, e))
        text = (corpus.load_quran() or {}).get(key, "").strip()
    if not text:
        raise PermanentError("الآية %s مش موجودة في النص العثماني المتحقق منه" % key)
    return text


def fetch(keys, path=None, opener=None):
    """يسحب التفسير من المورد ويكتب الملف. بيرجع (عدد الآيات، البصمة الجديدة)."""
    path = path or TAFSIR_FILE
    verses, _why = load(path)
    verses = dict(verses)
    meta = {}
    raw = _read(path)
    if raw:
        try:
            meta = (json.loads(raw.decode("utf-8")) or {}).get("_meta", {})
        except (UnicodeDecodeError, ValueError):
            meta = {}
    open_ = opener or urllib.request.urlopen
    for key in keys:
        req = urllib.request.Request(TAFSIR_API.format(key=key),
                                     headers={"User-Agent": USER_AGENT})
        with open_(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = clean((body.get("tafsir") or {}).get("text"))
        if not text:
            raise PermanentError("المورد رجع تفسير فاضي للآية %s" % key)
        verses[key] = text
    import datetime
    meta.update({"source": TAFSIR_SOURCE, "api": TAFSIR_API,
                 "fetched_at": datetime.date.today().isoformat(),
                 "note": "نصوص التفسير الميسّر كما وردت من المورد. أي تعديل يدوي "
                         "بيغيّر البصمة والبناء بيقف لحد ما تتثبت بصمة جديدة."})
    payload = json.dumps({"_meta": meta, "tafsir": dict(sorted(verses.items()))},
                         ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(payload)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return len(verses), digest


_SENTENCE = re.compile(r"(?<=[؛.:!؟،])\s+")
_TAGS = re.compile(r"<[^>]+>")


def clean(text):
    """يشيل وسوم HTML اللي بترجع مع التفسير من المورد (زي <span class=...>)."""
    return re.sub(r"\s+", " ", _TAGS.sub(" ", str(text or ""))).strip()


def split(text, max_chars=130, max_chunks=6):
    """يقسّم التفسير على جمل، ويلف كل جزء في ≤max_chars حرف، بحد أقصى max_chunks.

    الزيادة بتتدمج في آخر جزء بدل ما تتقطع (مفيش كلام بيضيع).
    """
    text = clean(text)
    if not text:
        return []
    pieces = [p.strip() for p in _SENTENCE.split(text) if p.strip()]
    target = max(85, min(max_chars, -(-len(text) // max_chunks)))
    parts, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + 1 + len(piece) > target and len(parts) < max_chunks - 1:
            parts.append(cur)
            cur = piece
        else:
            cur = (cur + " " + piece).strip()
    if cur:
        parts.append(cur)
    return parts


def surah_name(number):
    """اسم السورة من رقمها، من خريطة المشروع نفسها."""
    from autovideo.script.religious import SURAH_NAMES
    for name, num in SURAH_NAMES.items():
        if num == int(number):
            return name
    return ""


def ref_label(key):
    """«سورة الشرح: ٥» من «94:5»."""
    try:
        s, a = str(key).split(":")
        name = surah_name(int(s))
    except (ValueError, TypeError):
        return ""
    return ("سورة %s: %s" % (name, a)) if name else ""


def build(verse_key, out_dir, style="a", max_chunks=None, render_fn=None, log=print,
          bg_dir=None):
    """يبني شرائح الشرح: غلاف + الآية + التفسير موزّع + ختام.

    الملفات بتتسمى style_<a|b|c|d>_01.jpg ... عشان المقارنة بين الستايلات تبقى سهلة.
    الستايل d بياخد خلفية فوتوغرافية مختلفة لكل شريحة (فحص تفرّد بالهاش).
    """
    from autovideo import config
    from autovideo.carousel import backgrounds, islamic, photos
    render_fn = render_fn or islamic.render
    if max_chunks is None:
        # ستايل e: تفسير أكبر موزّع على شرائح أكتر (سقف إنستجرام ١٠ شرائح)
        max_chunks = 5 if style == "e" else 3
    verse_key = verse_key or default_verse()
    text = verse(verse_key)
    parts = split(tafsir_for(verse_key), max_chunks=max_chunks)
    if not parts:
        raise PermanentError("مفيش تفسير يتوزّع للآية %s" % verse_key)
    plan = [("cover", "", "")]
    plan.append(("verse", text, ref_label(verse_key)))
    ref = ref_label(verse_key)
    plan += [("body", part, ref) for part in parts]
    plan.append(("cta", "تابعونا للمزيد", ""))
    bgs = []
    if style == "e":
        # ستايل e: خلفيات ميوز الأربع المثبتة في الريبو، بترتيب الغلاف/الآية/التفسير/الختام
        bg_root = bg_dir or os.path.join(_DATA, "backgrounds")
        files = sorted(glob.glob(os.path.join(bg_root, "golden-*")))
        if not files:
            raise PermanentError("مفيش خلفيات كاروسيل في %s" % bg_root)
        # الخلفيات بتلف بالترتيب لو الشرائح أكتر من عددها (e بقى ٨-٩ شرائح)
        bgs = [files[i % len(files)] for i in range(len(plan))]
        log("CAROUSEL e: %d خلفية من %s" % (len(bgs), bg_root))
    if style == "d":
        photo_dir = bg_dir or os.path.join(config.BASE, "assets", "carousel_bg")
        files = photos.ensure(photo_dir)
        if not files:
            raise PermanentError("مفيش خلفيات فوتوغرافية متاحة للستايل d")
        # مسافة أكبر من الافتراضي: صور الليل المتشابهة مالهاش لازمة في كاروسيل واحد
        picked, _h, seen = [], {}, []
        for f in files:
            h = backgrounds.average_hash(f)
            if any(backgrounds.distance(h, other) < PHOTO_MIN_DISTANCE for other in seen):
                continue
            picked.append(f)
            seen.append(h)
            if len(picked) >= len(plan):
                break
        bgs = list(picked)
        if not bgs:
            raise PermanentError("الخلفيات المتاحة كلها متشابهة - مفيش تفرّد")
        base = list(bgs)
        i2 = 0
        while len(bgs) < len(plan):
            bgs.append(base[i2 % len(base)])
            i2 += 1
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for i, (role, body, sub) in enumerate(plan, start=1):
        path = os.path.join(out_dir, "style_%s_%02d.jpg" % (style, i))
        kw = {"sub": sub}
        if style in ("d", "e"):
            kw["bg"] = bgs[i - 1]
        render_fn(style, role, body, path, **kw)
        out.append(path)
    log("CAROUSEL %s: %d شريحة (غلاف + آية + %d تفسير + ختام) في %s"
        % (style, len(out), len(parts), out_dir))
    return out


ADHKAR_SOURCE = "مكتبة الأذكار"
ADHKAR_TAGLINE = "أذكار"


def hard_wrap(text, max_chars=110):
    """يقسّم نص طويل لكلمات لحد max_chars للحتة (احتياطي لو مفيش ترقيم)."""
    words = str(text).split()
    out, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out


def wrap_balanced(text, max_chars=110, min_part=40):
    """يقسّم نص طويل بالتساوي على شرائح، مش بيملا الأول ويترك فتافيت.

    `hard_wrap` كان بيملا الشريحة لـmax_chars وبعدها بيسيب الذيل شريحة لوحده
    (ذكر «بسم الله الذي لا يضر...» طلع منه شريحة فيها «الْعَلِيمُ)) (ثلاث
    مرَّات).» بس). هنا بنحسب عدد الشرائح من الطول، ونقسم على طول متوازن،
    وأي جزء أقصر من min_part بيتدمج في اللي قبله.
    """
    text = str(text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    words = text.split()
    n = -(-len(text) // max_chars)          # عدد الشرائح المطلوبة
    target = -(-len(text) // n)             # طول متوازن لكل شريحة
    parts, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > target:
            parts.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        parts.append(cur)
    merged = []
    for part in parts:
        if merged and len(part) < min_part:
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)
    return merged


def build_texts(texts, out_dir, style="e", title="", source=ADHKAR_SOURCE,
                render_fn=None, log=print, bg_dir=None, cta="تابعونا للمزيد",
                max_chars=110, max_chunks=3, subs=None, tagline=ADHKAR_TAGLINE,
                max_slides=10):
    """كاروسيل من نصوص جاهزة (أذكار) بنفس هوية ستايل e.

    النص القرآني (بين قوسي آية) بيتفضل كامل على شريحة واحدة والخط يصغّر
    لوحده - النص القرآني مايتقطعش. الدعاء العادي يتقسّم لو طويل.
    """
    from autovideo.carousel import html_render
    render_fn = render_fn or html_render.render
    if not texts:
        raise PermanentError("مفيش نصوص يتعمل منها كاروسيل")
    plan = [("cover", "", "")]
    for i, text in enumerate(texts):
        raw_text = str(text)
        quranic = "\ufd3f" in raw_text
        body_text = raw_text.replace("*", " ۞ ")
        if quranic:
            parts = [body_text]
        else:
            parts = []
            for _p in split(body_text, max_chars=max_chars, max_chunks=max_chunks):
                parts += wrap_balanced(_p, max_chars)
            parts = parts[:max_chunks] if parts else []
        sub = ""
        if subs and i < len(subs) and subs[i]:
            sub = str(subs[i])
        if len(plan) + len(parts) > max_slides - 1:
            break
        role = "verse" if quranic else "body"
        for k, part in enumerate(parts):
            plan.append((role, part, sub if k == 0 else ""))
    plan.append(("cta", cta, ""))
    bg_root = bg_dir or os.path.join(_DATA, "backgrounds")
    files = sorted(glob.glob(os.path.join(bg_root, "golden-*")))
    if not files:
        raise PermanentError("مفيش خلفيات كاروسيل في %s" % bg_root)
    bgs = [files[i % len(files)] for i in range(len(plan))]
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for i, (role, body, sub) in enumerate(plan, start=1):
        path = os.path.join(out_dir, "style_%s_%02d.jpg" % (style, i))
        render_fn(style, role, body, path, sub=sub, bg=bgs[i - 1],
                  source=source, tagline=(title or tagline))
        out.append(path)
    log("CAROUSEL %s: %d شريحة أذكار (غلاف + %d نص + ختام) في %s"
        % (style, len(out), len(out) - 2, out_dir))
    return out


def main(argv=None):
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        print("usage: python -m autovideo.carousel.explain --fetch 94:5,2:153")
        return 2
    mode, keys = args[0], " ".join(args[1:])
    if mode == "--build":
        key = args[1]
        style = args[2] if len(args) > 2 else "a"
        out_dir = args[3] if len(args) > 3 else "/tmp/carousel-%s" % style
        paths = build(key, out_dir, style=style)
        for p in paths:
            print(p)
        return 0
    if mode == "--fetch":
        keys = [k.strip() for k in keys.replace(",", " ").split() if k.strip()]
        n, digest = fetch(keys)
        print("TAFSIR: %d آية في الملف" % n)
        print("TAFSIR_SHA256 = %s" % digest)
        return 0
    print("unknown mode: %s" % mode)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
