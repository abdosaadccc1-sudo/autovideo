"""مسار الكاروسيل: نصوص ← شرائح مرسومة ← ألبوم على فيسبوك.

التشغيل من pipelines.yml: `python -m autovideo.carousel.auto` (بـ--dry-run لو
النشر مقفول). مفيش توليد صور بالموديلات هنا: الرسم محلي عبر
`autovideo.quotes.lib.render_pil`، فالمسار ده مابيحرقش كوتة.
"""
import argparse
import tempfile

from autovideo import config
from autovideo.carousel import publish as publish_mod
from autovideo.carousel.build import build as build_slides

DEFAULT_SLIDES = 5


def lines_from_quotes(count, cfg=None):
    """نصوص الشرائح من مكتبة الحِكم (بدون موديل لو فيه قايمة أو نصوص جاهزة)."""
    from autovideo.quotes import lib as quotes_lib
    out = []
    for _ in range(max(count * 3, count)):
        text, _src = quotes_lib.pick_quote(cfg)
        text = str(text or "").strip()
        if text and text not in out:
            out.append(text)
        if len(out) >= count:
            break
    return out


def run(dry_run=True, slides=DEFAULT_SLIDES, title="", lines=None, work=None,
        cfg=None, render=None, log=print, http=None):
    """يبني الكاروسيل وينشره (فيسبوك). بيرجع تقرير {slides, publish}."""
    cfg = dict(config.CFG if cfg is None else cfg or {})
    cfg["carousel_enabled"] = True
    cfg["carousel_slides"] = int(slides)
    work = work or cfg.get("work_dir") or tempfile.mkdtemp(prefix="carousel-")
    texts = [t for t in (lines or []) if str(t).strip()] or lines_from_quotes(slides, cfg)
    if not texts:
        raise SystemExit("CAROUSEL: مفيش نص يتعمل منه شرائح")
    job = {"title": title or texts[0], "quote_text": title or texts[0],
           "scenes": [{"narration": t} for t in texts]}
    paths = build_slides(job, work, cfg, render=render, log=log)
    if not paths:
        raise SystemExit("CAROUSEL: مفيش شرائح اتعملت")
    kw = {"http": http} if http is not None else {}
    report = publish_mod.facebook_album(job, paths, cfg=cfg, dry_run=dry_run,
                                        log=log, **kw)
    return {"slides": paths, "publish": report}


def main(argv=None):
    ap = argparse.ArgumentParser(description="carousel pipeline: slides + facebook album")
    ap.add_argument("--dry-run", action="store_true", help="اعمل الشرائح من غير نشر")
    ap.add_argument("--slides", type=int, default=DEFAULT_SLIDES)
    ap.add_argument("--title", default="")
    ap.add_argument("--line", action="append", default=[], help="نص شريحة (يتكرر)")
    ap.add_argument("--work", default="")
    args = ap.parse_args(argv)
    out = run(dry_run=args.dry_run, slides=args.slides, title=args.title,
              lines=args.line, work=args.work or None)
    rep = out["publish"]
    print("RESULT: CAROUSEL %s - %d شريحة%s"
          % ("DRY RUN" if rep.get("dry_run") else ("PUBLISHED" if rep.get("ok") else "FAILED"),
             len(out["slides"]),
             (" - %s" % rep.get("post_id")) if rep.get("post_id") else ""))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
