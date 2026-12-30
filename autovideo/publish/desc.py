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


def more_block(job, limit=3):
    """بلوك «شوف كمان»: آخر فيديوهات نفس العائلة بلينكاتها.

    ليه: المشاهد اللي بيخلص فيديو بيروح لنهاية القناة. لينك واحد لفيديو
    قريب من نفس النوع بيرجّعه يتفرج تاني، وده وقت مشاهدة ببلاش من غير أي
    نداء API — الأرقام كلها في history.json (كل سطر فيه `yt` و`kind`).

    بيرجع سلسلة فاضية لو مفيش أقل من فيديوهين: بلوك فيه لينك واحد بيقرا
    كإعلان مش كسلسلة.
    """
    try:
        from autovideo import history
        fam = str(job.get("kind") or "").split("@")[0].strip()
        me = str(job.get("video_id") or "").strip()
        rows = []
        for rec in reversed(history.load()):
            if len(rows) >= limit:
                break
            vid = str(rec.get("yt") or "").strip()
            title = str(rec.get("title") or "").strip()
            if not vid or not title or vid == me:
                continue
            if fam and str(rec.get("kind") or "").split("@")[0].strip() != fam:
                continue
            line = "- %s: https://youtu.be/%s" % (title[:80], vid)
            if line not in rows:
                rows.append(line)
        if len(rows) < 2:
            return ""
        return "\n\n▶️ شوف كمان من نفس السلسلة:\n" + "\n".join(rows)
    except Exception:
        return ""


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
    # المصادر بتيجي بشكلين: dict فيه title/url من فحص الحقائق، أو نص جاهز
    # (زي "سورة الكهف: الآيات ٩ إلى ٢٦" من مسار القرآن). الشكل التاني كان
    # بيوقّع الرفع كله بـ 'str' object has no attribute 'get' قبل أي طلب،
    # فبنقبل الاتنين.
    _sources = [x for x in (job.get("sources") or []) if x]
    srcs = [x for x in _sources if isinstance(x, dict) and x.get("url")]
    src_lines = ["- %s: %s" % (x.get("title") or x["url"], x["url"]) for x in srcs[:3]]
    src_lines += ["- %s" % str(x).strip() for x in _sources
                  if not isinstance(x, dict) and str(x).strip()][:3]
    if src_lines:
        out += "\n\n📚 مراجع للاستزادة:\n" + "\n".join(src_lines)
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
    if plat in (None, "yt"):
        out += more_block(job)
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
    if "#حكايات_النور" not in tags:
        tags = ["#حكايات_النور"] + tags
    j["hashtags"] = tags
    out = _base_desc(j, plat)
    old = "👍 لو الفيديو أفادك: لايك + اشتراك وفعّل زر الجرس 🔔\n💬 أكتر معلومة فاجأتك إيه؟ اكتبها في التعليقات"
    alts = [old,
            "🔔 اشترك وفعّل الجرس عشان يوصلك كل جديد\n💬 قولّنا رأيك في التعليقات",
            "👍 لايك لو استفدت، وشارك الفيديو مع حد يحتاجه\n💬 إيه المعلومة اللي عجبتك؟ اكتبها تحت"]
    return out.replace(old, random.choice(alts))
