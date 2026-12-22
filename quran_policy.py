# -*- coding: utf-8 -*-
"""سياسة اختيار القرّاء في النشر التلقائي العشوائي.
ملف الإعداد quran_policy.json (بيتعمل أول مرة لوحده، وتقدر تعدّله):
  {"allow": [...], "block": [...]}
  - لو allow فيه أسماء: النشر العشوائي بيختار منهم بس.
  - غير كده: بيستبعد القرّاء الأشهر الموجودين في block.
مهم: ده بيقلل احتمال البلاغات بس، ما بيدّيش إذن. الإذن لازم يتأكد من شروط مصدر التسجيل.
عرض القائمة:  python quran_policy.py"""
import json, os, re

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "quran_policy.json")

DEFAULT_BLOCK = [
    "الحصري", "المنشاوي", "عبد الباسط", "عبدالباسط", "المعيقلي", "العفاسي", "مشاري راشد",
    "سعد الغامدي", "السديس", "الشريم", "الحذيفي", "الشاطري", "ياسر الدوسري", "ماهر المعيقلي",
    "أحمد العجمي", "ناصر القطامي", "بندر بليلة", "خالد الجليل", "فارس عباد", "محمد جبريل",
    "صلاح بوخاطر", "هزاع البلوشي", "محمد أيوب", "علي جابر", "عبدالله الجهني", "عبد الله الجهني",
    "عبدالله بصفر", "عبد الله بصفر", "وديع اليمني", "رعد الكردي", "عمار الملا", "إدريس أبكر",
    "محمد اللحيدان", "صلاح الهاشم", "توفيق الصايغ", "أحمد النفيس", "ياسر سلامة", "نبيل الرفاعي",
    "العجمي", "الغامدي", "القطامي", "الجهني", "بصفر", "بليلة", "الدوسري",
]

_TASHKEEL = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u0640]")


def norm(s):
    s = _TASHKEEL.sub("", str(s or ""))
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s).lower()


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return {"allow": list(d.get("allow") or []), "block": list(d.get("block") or [])}
    except Exception:
        d = {"allow": [], "block": DEFAULT_BLOCK}
        try:
            with open(FILE, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        return d


def allowed(name):
    cfg = load()
    n = norm(name)
    if cfg["allow"]:
        return any(norm(a) in n for a in cfg["allow"] if norm(a))
    return not any(norm(b) in n for b in cfg["block"] if norm(b))


if __name__ == "__main__":
    import mp3quran
    names = sorted({r["reciter"] for r in mp3quran.recordings() if "حفص" in r["rewaya"]})
    ok = [n for n in names if allowed(n)]
    print("قرّاء حفص: %d | مسموح: %d | مستبعد: %d" % (len(names), len(ok), len(names) - len(ok)))
    print("المسموحين:")
    for n in ok:
        print(" -", n)
