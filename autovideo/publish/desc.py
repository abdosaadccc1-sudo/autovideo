"""بناء وصف الفيديو لكل منصة: الفصول، المراجع، حقوق الصور، والروابط."""
import json
import os
import random

from autovideo import config
from autovideo.media.video import duration


def links_block(plat):
    """روابط أو حسابات المنصات من social_links.json، أو سلسلة فاضية."""
    try:
        with open(os.path.join(config.BASE, "social_links.json"), encoding="utf-8") as f:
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


def ig_caption(job):
    """كابشن إنستجرام: العنوان وأول فقرة وسؤال وروابط."""
    title = str(job.get("title") or job.get("topic") or "").strip()
    desc = str(job.get("description") or "").strip()
    first = desc.split("\n\n")[0].strip()[:350]
    tags = " ".join(str(x).strip() for x in (job.get("hashtags") or [])[:5] if str(x).strip())
    parts = [title, first, "💬 رأيك إيه؟ اكتبه في التعليقات", "🔔 تابع الصفحة عشان يوصلك كل جديد"]
    cap = "\n\n".join(x for x in parts if x) + links_block("ig")
    return (cap + "\n\n" + tags).strip()[:2200]


def _base_desc(job, plat=None):
    if plat == "tt":
        try:
            _d = str(job.get("description") or "").strip().split("\n\n")[0].strip()[:220]
            _tg = " ".join(str(x).strip() for x in (job.get("hashtags") or [])[:5] if str(x).strip())
            _p = [_d, "💬 رأيك إيه؟ اكتبه في التعليقات", "❤️ تابعني عشان يوصلك كل جديد"]
            return ("\n\n".join(x for x in _p if x) + links_block("tt") + "\n\n" + _tg).strip()
        except Exception:
            pass
    home = config.BASE
    # طول المقدمة الفعلي: بيتسجل وقت الدمج، وإلا من الملفات لو موجودة
    intro_d = float(job.get("intro_d") or 0.0)
    if not intro_d:
        for cand in (f"{config.WORK}/intro_n.mp4", f"{home}/intro.mp4"):
            if os.path.exists(cand):
                try:
                    intro_d = duration(cand)
                except Exception:
                    pass
                break
    t, lines = intro_d, []
    if intro_d >= 10:
        lines.append("0:00 المقدمة")
    for i, c in enumerate(job.get("chapters", [])):
        ts = 0 if (i == 0 and intro_d < 10) else t
        m, sec = divmod(int(ts), 60)
        lines.append(f"{m}:{sec:02d} {c}")
        try:
            t += duration(f"{config.WORK}/{i}.mp3") + 0.4
        except Exception:
            break
    out = job.get("description") or ""
    if len(lines) >= 3:
        out += "\n\n⏱ الفصول:\n" + "\n".join(lines)
    # job["sources"] ممكن يجي قايمة روابط نصية (زي اللي بيكتبها الكاتب) أو
    # قايمة {"title","url"} (زي اللي بيكتبها فحص الحقائق). الشكلين بيتقروا،
    # وإلا الرفع كله بيقع بـAttributeError قبل ما يبدأ.
    srcs = []
    for x in job.get("sources") or []:
        if isinstance(x, dict):
            if x.get("url"):
                srcs.append({"title": str(x.get("title") or ""), "url": x["url"]})
        elif isinstance(x, str) and x.strip():
            srcs.append({"title": "", "url": x.strip()})
    if srcs:
        out += "\n\n📚 مراجع للاستزادة:\n" + "\n".join(
            ("- %s: %s" % (x["title"], x["url"])) if x.get("title")
            else ("- %s" % x["url"]) for x in srcs[:3])
    try:
        cr = json.load(open(f"{config.WORK}/credits.json", encoding="utf-8"))
        clips = [c for c in (cr or []) if str(c.get("kind")) == "video"]
        pics = [c for c in (cr or []) if str(c.get("kind")) != "video"]
        if pics:
            out += "\n\n📷 الصور من ويكيميديا كومنز:\n" + "\n".join(
                "- %s%s (%s) %s" % (c["title"], " - " + c["artist"] if c.get("artist") else "",
                                    c["license"], c["url"]) for c in pics[:12])
        if clips:
            out += "\n\n🎬 مقاطع فيديو من Pixabay:\n" + "\n".join(
                "- %s%s" % (c.get("title") or "مقطع",
                            " - " + c["artist"] if c.get("artist") else "")
                for c in clips[:8])
    except Exception:
        pass
    _cta = {"yt": "👍 لو الفيديو أفادك: لايك + اشتراك وفعّل زر الجرس 🔔\n💬 أكتر معلومة فاجأتك إيه؟ اكتبها في التعليقات",
            "fb": "👍 تابع الصفحة وشارك الفيديو مع حد يهمه الموضوع\n💬 رأيك إيه؟ اكتبه في التعليقات"}
    out += "\n\n" + _cta.get(plat, _cta["yt"])
    if config.CFG.get("channel_url"):
        out += "\n" + config.CFG["channel_url"]
    out += links_block(plat)
    out += "\n\n" + " ".join(job.get("hashtags", [])[:3])
    return out.strip()


def build_desc(job, plat=None):
    """الوصف النهائي. سطر الحث بيتنوع عشوائياً زي النسخة القديمة."""
    j = dict(job)
    tags = [str(x).strip() for x in (job.get("hashtags") or []) if str(x).strip()]
    if "#تعلم_واكتشف" not in tags:
        tags = ["#تعلم_واكتشف"] + tags
    j["hashtags"] = tags
    out = _base_desc(j, plat)
    old = "👍 لو الفيديو أفادك: لايك + اشتراك وفعّل زر الجرس 🔔\n💬 أكتر معلومة فاجأتك إيه؟ اكتبها في التعليقات"
    alts = [old,
            "🔔 اشترك وفعّل الجرس عشان يوصلك كل جديد\n💬 قولّنا رأيك في التعليقات",
            "👍 لايك لو استفدت، وشارك الفيديو مع حد يحتاجه\n💬 إيه المعلومة اللي عجبتك؟ اكتبها تحت"]
    return out.replace(old, random.choice(alts))
