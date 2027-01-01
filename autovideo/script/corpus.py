"""مصدر النصوص اللي حارس الدقة الشرعية بيتحقق بيها: القرآن والأحاديث.

القرآن:
- النص: Tanzil Quran Text (Uthmani, Version 1.1) من tanzil.net، من رابط
  التحميل المثبت في QURAN_URL.
- الملف اللي بيتقرا نسخة حرفية من الملف المنزّل (بما فيه بلوك حقوق Tanzil
  اللي الترخيص بيطلب الحفاظ عليه)، وبيتخزن في الكاش مش في الريبو.
- البصمة sha256 للنص اللي بنقبله، مسجّلة هنا مرة واحدة: QURAN_SHA256.
- التحميل مش بيحصل وقت التشغيل: `python -m autovideo.script.corpus --fetch`
  بينزّل، ويتحقق من البصمة والعدد، وبعدين يكتب الملف. لو البصمة مختلفة
  ما بيكتبش حاجة.
- الملف مش بيتحط في الريبو (1.4 ميجا) وبيتكتب في كاش المستخدم:
  $XDG_CACHE_HOME/autovideo/quran-uthmani.txt (أو ~/.cache/autovideo/...).
  في CI: خطوة واحدة بتعمل fetch، ومجلد الكاش بيتحفظ بين التشغيلات، فمفيش
  تنزيل في كل تشغيل.
- أماكن البحث بالترتيب: AV_QURAN_FILE (مسار صريح)، ثم ملف الكاش، ثم
  autovideo/data/quran-uthmani.txt لو حد حطه هناك.
- التشغيل والاختبارات بيقروا الملف المخزّن من غير نت.
- أي مشكلة في الملف (مش موجود، بصمته غلط، عدد الآيات ناقص، أول آية مش
  البسملة) = النص مش موثوق = {}، والحارس بيفضل مقفول، وسطر واحد في اللوج
  عشان اللوج ما يتغرقش بسطر لكل جملة.

الأحاديث:
- autovideo/data/hadith_ok.json: كل حديث بمجموعته ورقمه ونصه والعبارة اللي
  بنتعرف بيها عليه في السكربت ومصدره.
- اللي ناقصه مجموعة أو رقم أو نص أو عبارة أو مصدر بيتشال من القايمة، واللي
  عبارته مش موجودة في نصه بيتشال معاه: الشك معناه إسقاط.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request

from autovideo.errors import PermanentError

QURAN_URL = ("https://tanzil.net/pub/download/index.php"
             "?quranType=uthmani&outType=txt-2&agree=true")
QURAN_SOURCE = "Tanzil Quran Text (Uthmani, Version 1.1) - tanzil.net"
# بصمة أسطر الآيات بس (الهيدر مستثنى): تانزيل بتغيّر سطر الحقوق كل سنة
# (2007-2026 → 2007-2027 في ١ يناير ٢٠٢٧)، ولو حسبنا البصمة على الملف كله
# الحارس كان بيقفل على نص ما اتغيرش فيه حرف. أي تغيير في أسطر الآيات نفسها
# بغيّر البصمة دي، فالرفض لسه fail-closed.
QURAN_SHA256 = "36da55e256f54f4838b6fa1c78781734346c8d9ffde52daf5a3cbfa32626a08c"
QURAN_AYAHS = 6236
QURAN_SURAS = 114
BASMALA_1_1 = "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ"
OPENING_2_255 = "ٱللَّهُ لَآ إِلَٰهَ إِلَّا هُوَ ٱلْحَىُّ"

_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "data")
HADITH_FILE = os.path.abspath(os.path.join(_DATA_DIR, "hadith_ok.json"))
# نسخة داخل الحزمة: اختيارية، بتتقرا لو موجودة (مش موجودة في الريبو).
BUNDLED_FILE = os.path.abspath(os.path.join(_DATA_DIR, "quran-uthmani.txt"))


def _cache_dir():
    """مجلد الكاش اللي الـfetch بيكتب فيه، وبيتحفظ بين تشغيلات الـCI."""
    env = (os.environ.get("AV_QURAN_DIR") or "").strip()
    if env:
        return os.path.abspath(env)
    base = (os.environ.get("XDG_CACHE_HOME") or "").strip()
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "autovideo")


# مكان التنزيل الافتراضي (الكاش). القراءة بتدوّر في كل الأماكن تحت.
QURAN_FILE = os.path.join(_cache_dir(), "quran-uthmani.txt")


def _search_paths():
    """أماكن نص القرآن بالترتيب: مسار صريح، ثم الكاش، ثم جوه الحزمة."""
    out = []
    env = (os.environ.get("AV_QURAN_FILE") or "").strip()
    if env:
        out.append(os.path.abspath(env))
    for p in (QURAN_FILE, BUNDLED_FILE):
        p = os.path.abspath(p)
        if p not in out:
            out.append(p)
    return out


_AYAH_LINE = re.compile(r"^(\d{1,3})\|(\d{1,3})\|(.+)$")
_TASHKEEL = re.compile("[\u064B-\u0652\u0670\u06D6-\u06ED\u06E5\u06E6\u0640]")
_ALEF = re.compile("[\u0623\u0625\u0622\u0671\u0627]")

_CACHE = {}
_LOGGED = set()


def _log_once(line):
    """سطر واحد في اللوج لكل مشكلة، مش سطر لكل جملة في السكربت."""
    if line in _LOGGED:
        return
    _LOGGED.add(line)
    try:
        print("[corpus] %s" % line, file=sys.stderr)
    except Exception:
        pass


def match_norm(text):
    """تطبيع للمقارنة بين الرسم العثماني والنص اللي بيتكتب في السكربت.

    التشكيل وعلامات المصحف بتتشال، وألف بأي شكل بتتوحد، وبعد كده الألف نفسها
    بتتشال من الطرفين: الرسم العثماني بيكتب ألف خنجرية في «هَٰذَا» و«رَحْمَٰن»
    و«أَعْطَيْنَٰكَ»، والكتابة العادية بتكتبها في بعض الكلمات وب تسيبها في
    غيرها. المقارنة بالشكلين لازم تشتغل، وإلا آية صحيحة تترفض.
    """
    t = _TASHKEEL.sub("", str(text or ""))
    t = _ALEF.sub("ا", t).replace("\u0649", "\u064A").replace("\u0629", "\u0647")
    t = t.replace("ا", "")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split()).lower()


def _flat(text):
    """تطبيع داخلي لعبارة الحديث جوه نصه (من غير شيل الألف)."""
    t = _TASHKEEL.sub("", str(text or ""))
    t = _ALEF.sub("ا", t).replace("\u0649", "\u064A").replace("\u0629", "\u0647")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split()).lower()


def parse_ayahs(body):
    """{«سورة:آية»: النص} من الملف الخام. سطور حقوق النشر بتتخطى."""
    out = {}
    for line in str(body or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = _AYAH_LINE.match(line)
        if not m:
            continue
        sura, aya = int(m.group(1)), int(m.group(2))
        key = "%d:%d" % (sura, aya)
        if key in out:
            return {}, "duplicate ayah %s in the bundled text" % key
        text = m.group(3).strip()
        # تنزيل تنزيل بالأرقام بيحط البسملة قبل أول آية في كل سورة (ما عدا
        # الفاتحة، لأن البسملة آيتها الأولى، والتوبة، اللي مش فيها بسملة).
        # البسملة مش جزء من الآية، فبتتشال من المؤشر عشان مطابقة اللفظ تشتغل.
        if aya == 1 and sura not in (1, 9) and text.startswith(BASMALA_1_1):
            text = text[len(BASMALA_1_1):].strip()
        out[key] = text
    return out, ""


def self_check(ayahs):
    """سبب رفض النص، أو "" لو سليم: العدد، والسور، والبسملة، وبداية آية الكرسي."""
    if len(ayahs) != QURAN_AYAHS:
        return "bundled text has %d ayahs, expected %d" % (len(ayahs), QURAN_AYAHS)
    suras = {int(k.split(":")[0]) for k in ayahs}
    if len(suras) != QURAN_SURAS or min(suras) != 1 or max(suras) != QURAN_SURAS:
        return "bundled text has %d suras, expected %d" % (len(suras), QURAN_SURAS)
    if ayahs.get("1:1") != BASMALA_1_1:
        return "1:1 is not the basmala line"
    if not ayahs.get("2:255", "").startswith(OPENING_2_255):
        return "2:255 does not open with the known line"
    return ""


def body_bytes(raw):
    """بايتات أسطر الآيات بس: بنشيل سطور الهيدر (اللي بتبدأ بـ#) والسطور الفاضية.

    البصمة بتتحسب على المتن مش على هيدر الحقوق، عشان تعديل سطر الحقوق
    السنوي ما يقفلش الحارس على نص سليم.
    """
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    lines = [ln for ln in raw.split(b"\n")
             if ln.strip() and not ln.lstrip().startswith(b"#")]
    return b"\n".join(lines)


def read_quran(path=None):
    """(النص، سبب الرفض). النص {} لو الملف مش موثوق."""
    path = os.path.abspath(path or QURAN_FILE)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        return {}, "Quran text file is missing (%s)" % (e.strerror or e)
    digest = hashlib.sha256(body_bytes(raw)).hexdigest()
    if digest != QURAN_SHA256:
        return {}, "sha256 mismatch in the ayah lines: pinned %s..., file %s..." % (
            QURAN_SHA256[:12], digest[:12])
    try:
        body = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {}, "Quran text file is not valid UTF-8"
    ayahs, why = parse_ayahs(body)
    if why:
        return {}, why
    why = self_check(ayahs)
    if why:
        return {}, why
    return ayahs, ""


def load_quran(path=None):
    """نص القرآن {«سورة:آية»: النص}، أو {} لو مش موثوق (الحارس بيفضل مقفول).

    من غير مسار: بيدوّر في الكاش وبعدين جوه الحزمة، وأول ملف بيعدي البصمة
    والفحص هو اللي بيتقرا.
    """
    paths = _key(path)
    if paths not in _CACHE:
        text, why = {}, []
        for p in paths:
            got, problem = read_quran(p)
            if got:
                text = got
                break
            why.append("%s: %s" % (_label(p), problem))
        _CACHE[paths] = (text, "; ".join(why))
        if not text:
            _log_once("%s - the guard stays closed on Quran wording"
                      % _CACHE[paths][1])
    return _CACHE[paths][0]


def _label(path):
    """اسم المكان في رسالة الرفض: كاش ولا نسخة جوه الحزمة ولا مسار صريح."""
    path = os.path.abspath(path)
    if path == os.path.abspath(BUNDLED_FILE):
        return "bundled copy"
    if path == os.path.abspath(QURAN_FILE):
        return "cache copy"
    return path


def _key(path=None):
    return tuple([os.path.abspath(path)] if path else _search_paths())


def quran_reason(path=None):
    """سبب إن النص مش متاح، أو "" لو متاح."""
    load_quran(path)
    return _CACHE[_key(path)][1]


def find_quran():
    """أول ملف نص متحقق في الأماكن المعروفة، أو None لو مفيش."""
    for p in _search_paths():
        if not os.path.exists(p):
            continue
        text, _why = read_quran(p)
        if text:
            return p
    return None


def reset_cache():
    _CACHE.clear()
    _LOGGED.clear()


def fetch(path=None, url=None, opener=None):
    """ينزّل النص من Tanzil، ويتحقق من البصمة والعدد، وبعد كده يكتب الملف."""
    path = os.path.abspath(path or os.environ.get("AV_QURAN_FILE") or QURAN_FILE)
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(url or QURAN_URL,
                                 headers={"User-Agent": "autovideo-corpus/1"})
    with opener(req, timeout=60) as resp:
        raw = resp.read()
    digest = hashlib.sha256(body_bytes(raw)).hexdigest()
    if digest != QURAN_SHA256:
        raise PermanentError(
            "downloaded Quran ayah lines do not match the pinned sha256 "
            "(pinned %s..., got %s...) - nothing written"
            % (QURAN_SHA256[:12], digest[:12]))
    try:
        body = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise PermanentError("downloaded Quran text is not valid UTF-8 - nothing written")
    ayahs, why = parse_ayahs(body)
    if not why:
        why = self_check(ayahs)
    if why:
        raise PermanentError("%s - nothing written" % why)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, path)
    reset_cache()
    return len(raw)


def load_hadith(path=None):
    """الأحاديث المقبولة بعد التحقق: مجموعة ورقم ونص وعبارة ومصدر لكل حديث."""
    path = os.path.abspath(path or HADITH_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, entry in data.items():
        if str(key).startswith("_") or not isinstance(entry, dict):
            continue
        fields = ("collection", "text", "match", "source")
        if not all(str(entry.get(f) or "").strip() for f in fields):
            continue
        number = entry.get("number")
        if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
            continue
        phrase = _flat(entry["match"])
        if not phrase or phrase not in _flat(entry["text"]):
            continue
        out[key] = entry
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Quran/hadith corpus for the religious guard")
    ap.add_argument("--fetch", action="store_true",
                    help="download the pinned Tanzil text, verify the sha256, write it")
    ap.add_argument("--check", action="store_true", help="report what is bundled (default)")
    args = ap.parse_args(argv)
    if args.fetch:
        size = fetch()
        print("wrote %s (%d bytes, sha256 %s)" % (QURAN_FILE, size, QURAN_SHA256))
        return 0
    used = find_quran()
    text = load_quran(used) if used else {}
    if not text:
        print("Quran text is NOT trusted: %s" % (quran_reason() or "unknown reason"))
        print("run: python -m autovideo.script.corpus --fetch")
        return 1
    print("Quran: %d ayahs in %d suras from %s (sha256 %s) - ok"
          % (len(text), len({k.split(":")[0] for k in text}), used, QURAN_SHA256[:12]))
    print("Hadith: %d accepted entries" % len(load_hadith()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
