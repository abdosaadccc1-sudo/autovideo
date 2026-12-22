"""أوصاف فيديوهات القرآن: يوتيوب/فيسبوك، تيك توك، وإنستجرام."""
import json
import os
import re

from autovideo import config

SOCIAL_FILE = os.path.join(config.BASE, "social_links.json")
PLATFORMS = (("yt", "يوتيوب", "▶️"), ("fb", "فيسبوك", "👍"),
             ("tt", "تيك توك", "🎵"), ("ig", "إنستجرام", "📸"))


def _clean(t):
    return re.sub(r"[\u064B-\u065F\u0670]", "", str(t))


def _tag(t):
    t = re.sub(r"[^\w\s]", "", _clean(t)).strip()
    return "#" + re.sub(r"\s+", "_", t) if t else ""


def _links(path=None):
    try:
        with open(path or SOCIAL_FILE, encoding="utf-8") as f:
            L = json.load(f)
    except Exception:
        return ""
    rows = []
    for k, nm, ic in PLATFORMS:
        d = L.get(k) or {}
        v = d.get("url") or d.get("handle") or ""
        if v:
            rows.append("%s %s: %s" % (ic, nm, v))
    return ("\n\n📲 تابعنا على كل المنصات:\n" + "\n".join(rows)) if rows else ""


def _tags(title, who):
    reciter = str(who).split("(")[0].strip()
    t = ["#قرآن", "#تلاوة", "#القرآن_الكريم", _tag(title), _tag(reciter)]
    out = []
    for x in t:
        if x and x not in out:
            out.append(x)
    return out


def build_description(title, a1, a2, who, source="MP3Quran", path=None):
    reciter = str(who).split("(")[0].strip()
    return ("🎧 تلاوة خاشعة تريح القلب | %s - الآيات %d إلى %d بصوت %s\n\n"
            "استمع بتدبّر وشاركها صدقة جارية لك ولمن تحب 🤍\n"
            "💬 اكتب في التعليقات: من أي بلد تسمعنا؟\n"
            "🔔 تابعنا ليصلك كل جديد من التلاوات"
            "%s\n\n"
            "🎧 مصدر التسجيل: %s\n\n"
            "%s") % (title, a1, a2, reciter, _links(path), source, " ".join(_tags(title, who)))


def short_description(title, a1, a2, who, limit=150):
    """تيك توك: الحد 150 حرف، فبنقص الوسوم لحد ما يدخل."""
    reciter = str(who).split("(")[0].strip()
    head = "🎧 %s | %d-%d | %s" % (title, a1, a2, reciter)
    tail = "🤍 تابعني @ahmeedsaad25"
    tags = _tags(title, who)
    while True:
        s = (head + " " + tail + " " + " ".join(tags)).strip()
        if len(s) <= limit or not tags:
            break
        tags.pop()
    if len(s) > limit:
        s = (head + " " + " ".join(tags[:2])).strip()[:limit]
    return s


def ig_caption(title, a1, a2, who, path=None):
    reciter = str(who).split("(")[0].strip()
    handles = ""
    try:
        with open(path or SOCIAL_FILE, encoding="utf-8") as f:
            L = json.load(f)
        rows = []
        for k, nm, ic in PLATFORMS:
            h = (L.get(k) or {}).get("handle") or ""
            if h:
                rows.append("%s %s: %s" % (ic, nm, h))
        if rows:
            handles = "\n\n📲 تابعنا على:\n" + "\n".join(rows)
    except Exception:
        pass
    cap = ("🎧 %s | الآيات %d-%d بصوت %s\n\n"
           "استمع بتدبّر وشاركها صدقة جارية 🤍\n"
           "💬 من أي بلد تسمعنا؟ اكتب في التعليقات"
           "%s\n\n%s") % (title, a1, a2, reciter, handles, " ".join(_tags(title, who)))
    return cap[:2200]
