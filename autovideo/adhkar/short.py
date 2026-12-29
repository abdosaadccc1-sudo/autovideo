"""شورت الأذكار المعتمد: غلاف + كرتين، صورة full-bleed، نص كبير فوقها،
وتلاوة متصلة من سورة الروم (١٧–٢٠) بصوت ياسر الدوسري من أول فريم لآخر فريم.

المسار الوحيد لرسم الأذكار: reel.make_image بيستخدم card_full اللي هنا.
"""

import json
import os
import re
import subprocess

from . import card_full, library
from ..quran import mp3quran

W, H = 1080, 1920
SURAH = 30
FIRST, LAST = 17, 20
READ_ID = 92          # ياسر الدوسري — حفص عن حفص مرتل
BG = ("bg/sq-desert.jpg", "bg/sq-arch.jpg")


def ensure_bg(base_dir="."):
    """يفك الخلفيتين من b64 لو ملفات jpg مش موجودة في الشيكأوت."""
    import base64
    for name in ("sq-desert", "sq-arch"):
        jpg = os.path.join(base_dir, "bg", name + ".jpg")
        b64 = jpg + ".b64"
        if not os.path.isfile(jpg) and os.path.isfile(b64):
            os.makedirs(os.path.dirname(jpg), exist_ok=True)
            with open(b64, encoding="utf-8") as f:
                data = base64.b64decode(f.read())
            with open(jpg, "wb") as f:
                f.write(data)
    return [os.path.join(base_dir, "bg", n + ".jpg") for n in ("sq-desert", "sq-arch")]


def strip_alternates(text):
    """ينضّف النص للعرض: يشيل البديل بين قوسين مربعة (صيغة المساء)،

    ويشيل الأقواس المزدوجة ((...)) اللي المصدر بيحدّد بيها الذكر — كانت
    بتطلع على الكارت زي ما هي (٢٩ ديسمبر: «عبود وافق على العينة بس الأقواس
    تشيلها»)، فهي علامة تحرير مش جزء من النص المنشور.
    """
    prev = None
    t = str(text or "")
    while prev != t:
        prev = t
        t = re.sub(r"\[[^\[\]]*\]", "", t)
        t = re.sub(r"\(\s*\(([^()]*)\)\s*\)", r"\1", t)
        t = re.sub(r"\(([^()]*)\)", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip()
    # مسافة قبل علامة ترقيم: «أَمْسَيْنَا ، وَبِكَ» → «أَمْسَيْنَا، وَبِكَ»
    # (٢٩ ديسمبر: عبود لاحظها على كارت العينة).
    return re.sub(r"\s+([،؛؟!:.])", r"\1", t).strip()


def pick(cat_index=0, count=1, dhikr_id=None):
    """أول `count` ذكر في التصنيف بعد تنظيف النص.

    dhikr_id: لو اتحدد، الشورت بيبني الذكر ده بالظبط (مش أول عنصر في التصنيف)،
    وده اللي بيخلي الدوران يكمل بدل ما يفضل يعيد نفس الذكر.
    """
    raw = json.load(open(library.RAW_FILE, encoding="utf-8"))
    cats = [c for c in raw if str(c.get("category", "")).strip()]
    cat = cats[cat_index % len(cats)]
    items = [it for it in (cat.get("array") or []) if str(it.get("text", "")).strip()]
    # ذكرين يقروا على الشاشة: نفضّل اللي نصه متوسط (٨–٤٥ كلمة) وبترتيبهم
    if dhikr_id is not None:
        want = [it for it in items if it.get("id") == dhikr_id]
        if want:
            return str(cat.get("category", "")).strip(), want[:1]
        # مش موجود في التصنيف: نكمل بالاختيار العادي بدل ما نفشل
        print("short.pick: dhikr %s not in %s, falling back" % (dhikr_id, cat.get("category")))
    ok = [it for it in items if 8 <= len(strip_alternates(it.get("text")).split()) <= 45]
    chosen = ok[:count] if len(ok) >= count else items[:count]
    return str(cat.get("category", "")).strip(), chosen


def _count_line(count):
    try:
        n = int(count or 1)
    except (TypeError, ValueError):
        n = 1
    return "تُقَالُ مَرَّةً وَاحِدَةً" if n == 1 else "تُقَالُ %d مَرَّاتٍ" % n


def build_cards(category, items, outdir, title=None, base_dir="."):
    """يرسم الغلاف + كروت الأذكار ويرجع مساراتها."""
    os.makedirs(outdir, exist_ok=True)
    ensure_bg(base_dir)
    n = len(items)
    paths = []
    cover = {
        "kind": "vt", "bg": os.path.join(base_dir, BG[0]),
        "out": os.path.join(outdir, "0000.png"),
        "kicker": "سلسلة الأذكار", "title": title or category,
        "page": "",
    }
    card_full.build(cover)
    paths.append(cover["out"])
    for i, it in enumerate(items, 1):
        job = {
            "kind": "vt", "bg": os.path.join(base_dir, BG[i % 2]),
            "out": os.path.join(outdir, "%04d.png" % i),
            "page": "%d من %d" % (i, n),
            "kicker": "%d · %s" % (i, category[:28]),
            "title": title or category,
            "text": strip_alternates(it.get("text")),
            "sub": _count_line(it.get("count")),
        }
        card_full.build(job)
        paths.append(job["out"])
    return paths


def ayah_audio(work=None, read_id=READ_ID):
    """مقطع الروم ١٧–٢٠ بصوت المشروع (edge-tts)، ومدته بالثواني.

    كنا بنقص المقطع من تلاوة mp3quran المنزّلة. التلاوات المنزّلة بتتحسب
    مطالبة حقوق عند ميتا (نفس سبب كتم ريل «أذكار الاستيقاظ من النوم»)،
    فالمصدر بقى صوت المشروع على قاعدة verse_audio. read_id باقي في التوقيع
    للتوافق ومش بيستخدَم.
    """
    from . import reel as _reel
    from .reel_video import probe_duration, speech_audio
    work = work or os.path.join("work", "quran")
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, "rum_tts.mp3")
    speech_audio(getattr(_reel, "VERSE", "") or "", out)
    return out, probe_duration(out)


def build_short(cat_index=0, out=None, work=None, base_dir=".", log=print, dhikr_id=None):
    """يبني الشورت كامل ويرجع مسار الملف."""
    out = out or os.path.join("work", "adhkar", "short.mp4")
    work = work or os.path.join("work", "adhkar", "build")
    os.makedirs(work, exist_ok=True)
    category, items = pick(cat_index, dhikr_id=dhikr_id)
    if not items:
        raise RuntimeError("مفيش أذكار في التصنيف %s" % category)
    cards = build_cards(category, items, os.path.join(work, "cards"), base_dir=base_dir)
    audio, seconds = ayah_audio(os.path.join(work, "audio"))
    log("adhkar short: %s — %d كارت، الصوت %.1f ث (صوت المشروع)" % (category, len(cards), seconds))

    cover = min(6.0, seconds * 0.15)
    rest = (seconds - cover) / max(1, len(cards) - 1)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        f.write("file '%s'\nduration %.2f\n" % (cards[0], cover))
        for p in cards[1:]:
            f.write("file '%s'\nduration %.2f\n" % (p, rest))
        f.write("file '%s'\n" % cards[-1])

    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
        "-i", audio, "-vf", "fps=12,scale=%d:%d,format=yuv420p" % (W, H),
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "26", "-tune", "stillimage", "-c:a", "aac", "-b:a", "128k",
        "-t", "%.2f" % seconds, "-movflags", "+faststart", out,
    ], check=True)
    return out
