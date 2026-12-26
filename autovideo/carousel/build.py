"""مولّد الكاروسيل: شرائح صور من نص المهمة، محفوظة في work/carousel.

قواعد المرحلة دي:
- المفتاح carousel_enabled مقفول افتراضيًا: المرحلة بتتولد بس لما يتفتح،
  ومفيش نشر هنا خالص. النشر مسؤولية مسار النشر، ولسه مش موصول.
- الستايل مش نهائي: الرسم بيمر عبر دالة render قابلة للاستبدال (افتراضيًا
  quotes.lib.render_pil) عشان الستايل يتغيّر من غير ما يتلمس المولّد.
- النص بيتاخد من مشاهد المهمة، ولو المشاهد أقل من عدد الشرائح بيكمّل العنوان،
  ولو لسه ناقص بيكرر آخر نص. الشريحة من غير نص مابتتعملش.
"""
import json
import os

DEFAULTS = {
    "carousel_enabled": False,   # مقفول لحد ما صاحب المشروع يختار الستايل
    "carousel_slides": 5,        # عدد الشرائح
    "carousel_dir": "carousel",  # اسم المجلد جوّه work
}

MIN_SLIDES = 2
MAX_SLIDES = 10


def _int(cfg, key, default, low, high):
    try:
        v = int((cfg or {}).get(key, default))
    except (TypeError, ValueError):
        v = default
    return max(low, min(high, v))


def slides_from_job(job, count=5):
    """نصوص الشرائح: المشاهد الأول، وبعدها العنوان، من غير تكرار."""
    job = job or {}
    texts = []
    for scene in job.get("scenes") or []:
        t = str(scene.get("narration") or "").strip()
        if t and t not in texts:
            texts.append(t)
    title = str(job.get("title") or job.get("topic") or "").strip()
    if title and title not in texts:
        texts.append(title)
    if not texts:
        return []
    out = texts[:count]
    while len(out) < count:
        out.append(texts[-1])
    return out


def build(job, work, cfg=None, render=None, log=print):
    """يرسم شرائح الكاروسيل ويسجّلها في job["carousel"]. بيرجع قايمة المسارات."""
    cfg = cfg or {}
    job = job if isinstance(job, dict) else {}
    if not (cfg.get("carousel_enabled", DEFAULTS["carousel_enabled"])):
        log("CAROUSEL: off (carousel_enabled=false) - الهيكل موجود والستايل لسه بيتحدد")
        return []
    count = _int(cfg, "carousel_slides", DEFAULTS["carousel_slides"], MIN_SLIDES, MAX_SLIDES)
    texts = slides_from_job(job, count)
    if not texts:
        log("CAROUSEL: مفيش نص يتعمل منه شرائح")
        return []
    if render is None:
        from autovideo.quotes.lib import render_pil as render
    out_dir = os.path.join(work, str(cfg.get("carousel_dir") or DEFAULTS["carousel_dir"]))
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for i, text in enumerate(texts, 1):
        path = os.path.join(out_dir, "slide_%02d.jpg" % i)
        render(text, out=path)
        paths.append(path)
    manifest = os.path.join(out_dir, "manifest.json")
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"slides": [{"n": i, "text": t, "path": p}
                              for i, (t, p) in enumerate(zip(texts, paths), 1)]},
                  f, ensure_ascii=False, indent=2)
    job["carousel"] = {"slides": paths, "manifest": manifest, "count": len(paths)}
    log("CAROUSEL: %d شريحة في %s" % (len(paths), out_dir))
    return paths
