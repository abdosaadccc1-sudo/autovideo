"""خط نص القرآن: Amiri Quran مثبّت بالهاش، ومفيش رجوع صامت لخط النظام.

سبب الملف ده: فيديو قرآن اتنشر وفيه مربعات فاضية مكان علامات الوقف والحركات
(‏U+06D6–U+06ED وU+0670 وغيرها)، لأن الخط اللي اترسم بيه مايغطيهاش، وlibass
بيبدّل الخط بالسكوت لما مش لاقيه. الحل هنا:

1) خط واحد معروف: Amiri Quran من مشروع Amiri (رخصة OFL)، بنزّله من إصدار
   مثبّت ونتحقق من sha256 قبل الاستخدام. لو التنزيل أو التحقق فشل، بنقف -
   ماينفعش نرسم نص قرآن بخط مش متأكدين منه.
2) سطر لوج دايم في كل رسمة: مسار الخط، اسم العيلة، الحجم، والهاش. أي تبديل
   صامت بعد كده يبان في اللوج.
3) فحص tofu: كل حرف في النص بيتقارن بصمته مع صمة حرف مش موجود في الخط
   (‏U+E000). لو الاتنين متطابقين يبقى الحرف بيرسم مربع فاضي، والبناء يقف.
"""
import hashlib
import io
import os
import shutil
import zipfile

AMIRI_QURAN_URL = ("https://github.com/aliftype/amiri/releases/download/1.003/"
                   "Amiri-1.003.zip")
AMIRI_QURAN_MEMBER = "Amiri-1.003/AmiriQuran.ttf"
AMIRI_QURAN_SHA256 = "e2a47644762d16bdfb6d33e0d8db8c6ff30beae84150ef5a705316bbd829455c"
AMIRI_QURAN_BYTES = 136920
AMIRI_QURAN_FILE = "font_quran.ttf"
UA = {"User-Agent": "autovideo/1.0 (personal documentary project)"}
# العلامات اللي نص القرآن المصحفي بيعتمد عليها، واللي الخطوط العادية بتفقدها.
QURAN_MARK_RANGES = ((0x0610, 0x061A), (0x0653, 0x0655), (0x0670, 0x0670),
                     (0x06D6, 0x06ED), (0x06E5, 0x06E6), (0x08F0, 0x08F2))
NOTDEF_PROBE = "\ue000"      # منطقة خاصة: مفيش خط بيرسمها، فبترسم .notdef


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path, want=None):
    """(صح؟، السبب): الحجم والهاش لازم يطابقوا المثبّت."""
    want = want or AMIRI_QURAN_SHA256
    if not os.path.exists(path):
        return False, "missing"
    size = os.path.getsize(path)
    if want == AMIRI_QURAN_SHA256 and size != AMIRI_QURAN_BYTES:
        return False, "size %d != %d" % (size, AMIRI_QURAN_BYTES)
    got = sha256_file(path)
    if got != want:
        return False, "sha256 %s != %s" % (got[:12], want[:12])
    return True, "ok"


def fetch(dest, url=AMIRI_QURAN_URL, opener=None, log=print):
    """بينزّل الإصدار المثبّت ويستخرج AmiriQuran.ttf، ويرجع المسار."""
    opener = opener or _open
    log("QURAN FONT: downloading %s" % url, flush=True)
    raw = opener(url)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        data = z.read(AMIRI_QURAN_MEMBER)
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    with open(dest, "wb") as fh:
        fh.write(data)
    return dest


def _open(url):
    import urllib.request
    return urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=120).read()


def ensure(base=None, opener=None, log=print):
    """مسار خط القرآن، بعد التحقق من الهاش. بيرمي لو ماقدرش يتأكد."""
    base = base or os.getcwd()
    path = os.path.join(base, AMIRI_QURAN_FILE)
    ok, why = verify(path)
    if not ok and why != "missing":
        log("QURAN FONT: cached font rejected (%s) - fetching again" % why, flush=True)
        os.remove(path)
        ok, why = False, "missing"
    if not ok:
        try:
            fetch(path, opener=opener, log=log)
        except Exception as e:
            raise SystemExit("QURAN FONT: cannot get Amiri Quran (%s: %s) - "
                             "refusing to render Quranic text with an unknown font"
                             % (type(e).__name__, str(e)[:120]))
        ok, why = verify(path)
        if not ok:
            raise SystemExit("QURAN FONT: downloaded font failed verification (%s)" % why)
    return path


def describe(path, log=print):
    """سطر اللوج الدايم: أي خط اترسم بيه فعلًا، وبأي هاش."""
    family = "?"
    try:
        from PIL import ImageFont
        family = ImageFont.truetype(path, 20).getname()[0]
    except Exception:
        pass
    line = ("QURAN FONT: %s | family=%s | %d bytes | sha256=%s"
            % (path, family, os.path.getsize(path), sha256_file(path)[:16]))
    log(line, flush=True)
    return line


def _bitmap(font, ch, size):
    from PIL import Image, ImageDraw
    img = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(img).text((size // 2, size // 2), ch, font=font, fill=255)
    return img.tobytes()


def missing_glyphs(path, text, size=48):
    """الحروف في النص اللي بتترسم .notdef (مربع فاضي)، كقايمة U+XXXX."""
    from PIL import ImageFont
    font = ImageFont.truetype(path, size)
    blank = _bitmap(font, NOTDEF_PROBE, size)
    missing = []
    for ch in sorted(set(text)):
        if ord(ch) < 0x80 or ch.isspace():
            continue
        if _bitmap(font, ch, size) == blank:
            missing.append("U+%04X" % ord(ch))
    return missing


def check_text(path, text, log=print):
    """بيرمي لو أي حرف في النص بيترسم مربع فاضي. ده اللي بيمنع النشر."""
    bad = missing_glyphs(path, text)
    if bad:
        msg = ("QURAN FONT: %d character(s) have no glyph in %s (%s) - "
               "rendering would publish empty boxes"
               % (len(bad), os.path.basename(path), " ".join(bad[:12])))
        log(msg, flush=True)
        raise SystemExit(msg)
    return True
