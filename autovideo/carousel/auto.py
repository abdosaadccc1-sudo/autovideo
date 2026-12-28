"""مسار الكاروسيل: نصوص ← شرائح مرسومة ← ألبوم على فيسبوك.

التشغيل من pipelines.yml: `python -m autovideo.carousel.auto` (بـ--dry-run لو
النشر مقفول). مفيش توليد صور بالموديلات هنا: الرسم محلي عبر
`autovideo.quotes.lib.render_pil`، فالمسار ده مابيحرقش كوتة.
"""
import argparse
import json
import os
import tempfile

from autovideo import config, history
from autovideo.carousel import backgrounds as bgs
from autovideo.carousel import publish as publish_mod
from autovideo.carousel import publish_dupe
from autovideo.carousel import render as render_mod
from autovideo.carousel.build import build as build_slides
from autovideo.carousel.cairo import cairo_tz
from autovideo.carousel import adhkar_split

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


def build_cards(texts, out_dir, bg_dir=None, render_fn=None, log=print, title="",
                allow=None):
    """غلاف + النصوص + CTA، بخلفية فريدة لكل شريحة وستايل واحد.

    الستايل الموحّد هو المطلوب: الكاروسيل لازم يبان مجموعة واحدة، والخلفية
    مابتتكررش (تحقق آلي بمسافة هامنج في backgrounds.pick_unique).
    """
    bg_dir = bg_dir or os.path.join(config.BASE, "quote_bgs")
    render_fn = render_fn or (lambda text, out, bg, role="body":
                              render_mod.render_slide(text, out, bg, role=role))
    texts = [str(t).strip() for t in (texts or []) if str(t).strip()]
    if not texts:
        return []
    need = len(texts) + 2                     # غلاف + نصوص + CTA
    bg_paths, _hashes = bgs.pick_unique(need, bg_dir, allow=allow)
    if len(bg_paths) < need and len(texts) > 1:
        # التفرّد مطلب صريح، فبدل ما نكرر خلفية بنقلل عدد النصوص.
        keep = max(1, len(bg_paths) - 2)
        if keep < len(texts):
            log("CAROUSEL: خلفيات فريدة %d بس (محتاجين %d) - قللت النصوص من %d لـ%d"
                % (len(bg_paths), need, len(texts), keep))
            texts = texts[:keep]
            need = len(texts) + 2
            bg_paths, _hashes = bgs.pick_unique(need, bg_dir, allow=allow)
    if len(bg_paths) < need:
        log("CAROUSEL: خلفيات مسموحة %d من %d مطلوبة - مفيش تفرّد كامل"
            % (len(bg_paths), need))
    base = list(bg_paths)
    i = 0
    while base and len(bg_paths) < need:
        bg_paths.append(base[i % len(base)])
        i += 1
    os.makedirs(out_dir, exist_ok=True)
    out = []
    cover = os.path.join(out_dir, "slide_01.jpg")
    # الغلاف اسم الحساب + سطر ثابت، مش أول حكمة (كانت بتتكرر مع شريحة ٢).
    render_fn("", cover, bg_paths[0], role="cover")
    out.append(cover)
    for i, text in enumerate(texts, start=2):
        path = os.path.join(out_dir, "slide_%02d.jpg" % i)
        render_fn(text, path, bg_paths[i - 1], role="body")
        out.append(path)
    cta = os.path.join(out_dir, "slide_%02d.jpg" % (len(texts) + 2))
    render_fn("تابعونا للمزيد", cta, bg_paths[-1], role="cta")
    out.append(cta)
    log("CAROUSEL: %d شريحة (غلاف + %d نص + CTA) في %s"
        % (len(out), len(texts), out_dir))
    return out


DELETES_FILE = "ops/carousel_deletes.json"


def process_deletes(path=None, cfg=None, log=print, **kw):
    """طابور مسح مقصود: بيمسح الـids المكتوبة في الملف بالظبط، ومش بيدوّر على غيره.

    المسح مش بيتكرر: اللي بيشغّل بيفضّي الملف بعد التنفيذ. بيرجع قائمة
    نتايج أو None لو مفيش طابور.
    """
    path = path or os.environ.get("CAROUSEL_DELETES_FILE") or DELETES_FILE
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as e:
        log("CAROUSEL: طابور المسح مش مقروء - %r" % (e,))
        return None
    ids = [str(x).strip() for x in ((data or {}).get("ids") or []) if str(x).strip()]
    if not ids:
        return None
    results = []
    for pid in ids:
        res = publish_dupe.delete_post(pid, cfg=cfg, log=log, **kw)
        ok = bool(res.get("ok"))
        results.append({"id": pid, "ok": ok, "error": res.get("error")})
        print("DELETED: %s %s" % (pid, "ok" if ok else
                                 ("FAILED - %s" % (res.get("error"),))))
    return results


TODAY_MARKERS = ("#أذكار", "#وقفة_مع_آية")


def today_line(out=None, log=print):
    """سطر TODAY: بوستات الصفحة النهاردة بالـid - من Graph، مش من اللوج اليدوي."""
    try:
        seen = publish_dupe.recent_posts(cfg=config.CFG, limit=10,
                                         log=lambda *a: None)
    except Exception as e:
        return "TODAY: تعذرت القراءة - %r" % (e,)
    if not seen.get("ok"):
        return "TODAY: تعذرت القراءة - %s" % (seen.get("error"),)
    day = publish_mod._cairo_day(publish_mod.datetime_now_iso())
    rows = []
    for p in (seen.get("posts") or []):
        when = str((p or {}).get("created_time") or "")
        if publish_mod._cairo_day(when) != day:
            continue
        msg = str((p or {}).get("message") or "")
        tags = [m for m in TODAY_MARKERS if m in msg]
        if tags:
            tag = max(tags, key=len)
            rest = msg.split(tag, 1)[1][:3]
            tags = [tag + (rest if rest[:1].isdigit() else "")]
        rows.append("%s@%s%s" % (p.get("id"), when[11:16],
                                 ("[" + ",".join(tags) + "]") if tags else ""))
    return "TODAY: %d بوست - %s" % (len(rows), " | ".join(rows) or "مفيش")


def write_result(out, path=None, log=print):
    """يكتب سطر النتيجة في GITHUB_STEP_SUMMARY وفي ملف JSON للـartifact.

    من غير السطر ده مفيش أثر مقروء للنشر: الخطوة تنجح ومحدش يعرف البوست اتعمل
    ولا لأ. الـid واللينك بيروحوا للاتنين.
    """
    rep = (out or {}).get("publish") or {}
    already = (out or {}).get("already_published")
    if already:
        # لينك البوست من الـid نفسه: permalink_url اللي راجع من فيسبوك بيحط
        # الـpage-post-id في مكان الـpage، فاللينك بيطلع غلط.
        _pid = str(already.get("id") or "")
        _page, _post = _pid.split("_", 1) if "_" in _pid else ("", "")
        _link = ("https://www.facebook.com/%s/posts/%s" % (_page, _post)
                 if _post else (already.get("permalink_url") or ""))
        line = "RESULT: CAROUSEL ALREADY PUBLISHED - %s - %s" % (_pid, _link)
    elif rep.get("dry_run"):
        line = "RESULT: CAROUSEL DRY RUN - %d شريحة" % len((out or {}).get("slides") or [])
    elif (out or {}).get("slot_guard_skipped"):
        line = "RESULT: CAROUSEL SLOT ALREADY HANDLED - %s" % (
            (out or {}).get("slot_guard_skipped"),)
    elif rep.get("ok") and rep.get("skipped"):
        line = "RESULT: CAROUSEL SKIPPED - %s" % (rep.get("post_id") or rep.get("slot_guard"))
    elif rep.get("published_but_unlocked"):
        line = "RESULT: CAROUSEL PUBLISHED BUT SLOT LOCK FAILED - %s - %s | %s" % (
            rep.get("post_id") or "-", rep.get("permalink") or "",
            (rep.get("error") or {}).get("detail") or "unknown lock error")
    elif rep.get("ok"):
        line = "RESULT: CAROUSEL PUBLISHED - %s - %s" % (
            rep.get("post_id"), rep.get("permalink") or "")
    else:
        line = "RESULT: CAROUSEL FAILED - %s" % (rep.get("error"),)
    _igr = ((out or {}).get("instagram") or [])
    if _igr:
        _i = _igr[0] or {}
        line += (" | IG ok=%s id=%s err=%s"
                 % (_i.get("ok"), _i.get("media_id") or "-",
                    _i.get("error") or "-"))
    _ig = (out or {}).get("instagram_probe")
    if _ig:
        line += (" | IG page=%s linked=%s pinned=%s sees=%s err=%s"
                 % (_ig.get("page_id") or "-", _ig.get("linked_ig") or "-",
                    _ig.get("pinned_ig") or "-", _ig.get("token_sees") or "-",
                    _ig.get("errors") or "-"))
    print(line)
    print(today_line(out, log=log))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as fh:
                fh.write("\n```\n%s\n```\n" % line)
        except OSError as e:
            log("CAROUSEL: مقدرتش أكتب في الـsummary - %r" % (e,))
    path = path or os.environ.get("CAROUSEL_RESULT_FILE") or \
        os.path.join(tempfile.gettempdir(), "carousel_result.json")
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"line": line, "publish": rep, "already_published": already,
                       "slides": (out or {}).get("slides") or []},
                      fh, ensure_ascii=False, indent=2)
        log("CAROUSEL: النتيجة اتكتبت في %s" % path)
    except OSError as e:
        log("CAROUSEL: مقدرتش أكتب ملف النتيجة - %r" % (e,))
    return line


KIND_MARKERS = {"adhkar": "#أذكار", "verse": "#وقفة_مع_آية"}

# الساعة (بتوقيت القاهرة) بتحدد نوع الكاروسيل: الأذكار ليها مواعيدها،
# وأي ساعة تانية = آية وتفسير. 15:00 تفضل آية.
SLOT_HOURS = {5: ("adhkar", 0), 17: ("adhkar", 0), 22: ("adhkar", 1)}


def _cairo_hour(now=None):
    """ساعة القاهرة دلوقتي - fallback لما مفيش ساعة سلوت معروفة."""
    from datetime import datetime
    if now is None:
        now = datetime.now(cairo_tz())
    return int(now.hour)


def _slot_hour(now=None, slot_hour=None):
    """ساعة السلوت اللي بنشتغل عليه: من الـinput، وإلا ساعة القاهرة الحالية.

    الباگ اللي ده بيصلحه: النوع كان بيتحدد من ساعة **بدء التشغيل**. لو سلوت
    17:00 اتأخر في طابور جيت هاب وبدأ 18:05، الساعة تبقى 18 فالنوع يتحول
    «آية وتفسير» بدل أذكار، والماركر يبقى #وقفة_مع_آية_18 فحارس التكرار
    ميلاقيش بوست النهاردة وينشر تاني. الساعة الصح هي ساعة السلوت نفسه،
    والـWorker عارفها وبيبعتها في input اسمه slot_hour.
    """
    raw = "" if slot_hour is None else str(slot_hour).strip()
    if raw:
        try:
            hour = int(raw.split(":")[0])
        except (TypeError, ValueError):
            hour = None
        if hour is not None and 0 <= hour <= 23:
            return hour
    return _cairo_hour(now)


def slot_mode(now=None, slot_hour=None):
    """(النوع، تصنيف الأذكار أو None) حسب ساعة السلوت."""
    return SLOT_HOURS.get(_slot_hour(now, slot_hour), ("verse", None))


def slot_marker(now=None, slot_hour=None):
    """ماركر الحارس للسلوت ده: النوع + الساعة (مثال: #أذكار_17).

    الحارس لازم يفرّق بالساعة: 05:30 و17:00 و22:00 كلهم أذكار بس محتواهم
    مختلف، ولو الماركر بالنوع بس، بوست الصباح بيمنع المساء.
    """
    hour = _slot_hour(now, slot_hour)
    kind = "adhkar" if hour in SLOT_HOURS else "verse"
    return "%s_%02d" % (KIND_MARKERS[kind], hour)


def _ig_wanted(instagram, cfg, log=print):
    """إنستجرام بيتشغّل لو --instagram أو لو فيه حساب مربوط في الإعدادات."""
    if instagram is not None:
        return bool(instagram)
    # الـaccessor الرسمي: مفتاح الحساب ممكن يكون باسم تاني في الإعدادات
    got = str(config.ig_user_id(cfg) or "").strip()
    log("CAROUSEL: فحص إنستجرام - flag=%r ig_id=%s keys=%s"
        % (instagram, bool(got),
           sorted(k for k in cfg if "ig" in k.lower() or "insta" in k.lower())))
    return bool(got)


def _ig_publish(out, job, paths, cfg, dry_run, image_urls, log, kw, hour=None):
    """ينشر كاروسيل إنستجرام: يرفع الشرائح الأول لو مفيش روابط."""
    from autovideo.carousel import host
    urls = [str(u).strip() for u in (image_urls or [])]
    if not dry_run:
        # حارس إنستجرام المستقل: الحارس بتاع فيسبوك بيرجع قبل ما نوصل هنا،
        # فبنسأل إنستجرام نفسه لو النهاردة اتنشر عليه نفس النوع.
        try:
            _seen = publish_mod.instagram_find_today(
                cfg=cfg, marker=str((job or {}).get("marker") or ""),
                base=KIND_MARKERS.get(str((job or {}).get("kind") or ""), ""),
                hour=(_cairo_hour() if hour is None else int(hour)),
                log=log, **kw)
        except Exception as _e:
            _seen = {"ok": False, "found": False, "error": repr(_e)[:120]}
        out["instagram_guard"] = _seen
        if _seen.get("found"):
            ig = {"ok": True, "dry_run": False, "skipped": True,
                  "media_id": _seen.get("id"),
                  "permalink": _seen.get("permalink"), "error": None}
            out["instagram"] = [ig]
            log("IG CAROUSEL: النهاردة منشور بالفعل على إنستجرام - %s"
                % (_seen.get("id"),))
            return ig
    if not urls and not dry_run:
        urls, host_report = host.commit_slides(paths, log=log)
        out["host"] = host_report
    ig = publish_mod.instagram_carousel(job, paths, cfg=cfg, dry_run=dry_run,
                                        log=log, urls=urls, **kw)
    out["instagram"] = [ig]
    if not ig.get("ok"):
        log("CAROUSEL: إنستجرام ما اتنشرش - %s" % (ig.get("error"),))
    return ig


def run(dry_run=True, slides=DEFAULT_SLIDES, title="", lines=None, work=None,
        cfg=None, render=None, log=print, http=None, style="e", bg_dir=None,
        verse="", instagram=None, image_urls=None, force_republish=False,
        adhkar_cat=None, adhkar_count=6, slot_hour=None):
    """يبني الكاروسيل وينشره (فيسبوك). بيرجع تقرير {slides, publish}."""
    cfg = dict(config.CFG if cfg is None else cfg or {})
    cfg["carousel_enabled"] = True
    cfg["carousel_slides"] = int(slides)
    work = work or cfg.get("work_dir") or tempfile.mkdtemp(prefix="carousel-")
    texts = [t for t in (lines or []) if str(t).strip()] or lines_from_quotes(slides, cfg)
    if not texts:
        raise SystemExit("CAROUSEL: مفيش نص يتعمل منه شرائح")
    # نوع الكاروسيل: --adhkar صريح، وإلا آية محددة، وإلا ساعة السلوت
    # (أذكار/آية). الساعة بتيجي من الـinput مش من وقت بدء التشغيل.
    hour = _slot_hour(slot_hour=slot_hour)
    log("CAROUSEL: slot hour=%02d (%s)" % (
        hour,
        "input=%r" % (slot_hour,) if str(slot_hour or "").strip()
        else "fallback: ساعة التشغيل"))
    _slot_kind, _slot_cat = slot_mode(slot_hour=hour)
    if adhkar_cat is None and not (verse or "").strip() and style == "e":
        adhkar_cat = _slot_cat
    kind = "adhkar" if adhkar_cat is not None else "verse"
    # نفس المفتاح اللي بيستخدمه مسار فيديو الأذكار القديم؛ كده الكاروسيل
    # والفيديو بيتعاملوا كتنفيذ واحد للموعد، مش نوعين مستقلين.
    slot_guard_key = history.slot_key(kind)
    marker = slot_marker(slot_hour=hour)
    base_title = title or texts[0]
    job = {"title": base_title,
           "quote_text": ("%s\n\n%s" % (base_title, marker)).strip(),
           "kind": kind, "marker": marker,
           "scenes": [{"narration": t} for t in texts],
           "verse_key": (verse or "").strip()}
    if style == "e" and adhkar_cat is not None:
        # أذكار بنفس هوية ستايل e: النصوص من مكتبة الأذكار زي ما هي، والتقسيم بس.
        from autovideo.adhkar import library
        from autovideo.carousel import explain, html_render
        cat = int(adhkar_cat)
        got = library.items(cat)
        raw_items = got.get("items") or []
        if not raw_items:
            raise SystemExit("CAROUSEL: مفيش أذكار في التصنيف %s (%s)"
                             % (cat, got.get("error")))
        # الصبح والمساء من نفس التصنيف: نفصل الصيغة والترتيب بساعة السلوت.
        items = adhkar_split.for_slot(raw_items, hour)
        if not items:
            raise SystemExit("CAROUSEL: مفيش أذكار مناسبة للساعة دي في التصنيف %s"
                             % cat)
        items = items[:max(1, int(adhkar_count))]
        texts = [x["text"] for x in items]
        def _ar(n):
            return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
        subs = [("تُقال %s مرات" % _ar(x["count"])) if int(x.get("count") or 1) > 1 else ""
                for x in items]
        cat_name = library.category_name(cat) or "أذكار"
        paths = explain.build_texts(texts, os.path.join(work, "carousel"), style="e",
                                    title=cat_name, subs=subs, log=log,
                                    render_fn=html_render.render)
        job["carousel"] = {"slides": paths, "count": len(paths), "style": "e",
                           "adhkar_cat": cat, "adhkar_title": cat_name}
    elif style == "e":
        # ستايل e: آية + تفسير من الكاش، وخلفيات ميوز الأربع، رسم HTML/Chrome.
        from autovideo.carousel import explain, html_render
        verse_key = str(job.get("verse_key") or cfg.get("carousel_verse")
                        or explain.default_verse()).strip()
        paths = explain.build(verse_key, os.path.join(work, "carousel"), style="e",
                              render_fn=html_render.render, log=log)
        job["carousel"] = {"slides": paths, "count": len(paths), "style": "e",
                           "verse": verse_key}
    elif style == "cards":
        paths = build_cards(texts, os.path.join(work, "carousel"), bg_dir=bg_dir,
                            render_fn=render, log=log, title=title)
        job["carousel"] = {"slides": paths, "count": len(paths), "style": "cards"}
    else:
        paths = build_slides(job, work, cfg, render=render, log=log)
    if not paths:
        raise SystemExit("CAROUSEL: مفيش شرائح اتعملت")
    kw = {"http": http} if http is not None else {}
    out = {"slides": paths, "publish": None, "instagram": [],
           "already_published": None}
    if dry_run and os.environ.get("CAROUSEL_IG_PROBE", "1") != "0":
        try:
            out["instagram_probe"] = publish_mod.instagram_probe(cfg=cfg, log=log)
        except Exception as e:
            log("IG PROBE: %s" % (repr(e)[:120],))
    force = bool(force_republish or job.get("force_republish"))
    if not dry_run and not force and history.published_today(slot_guard_key):
        log("CAROUSEL: slot already handled by another pipeline - %s; skipping all platforms"
            % slot_guard_key)
        out["slot_guard_skipped"] = slot_guard_key
        out["publish"] = {"ok": True, "dry_run": False, "skipped": True,
                          "slot_guard": slot_guard_key, "error": None}
        return out
    if not dry_run:
        # لا ننشر لو تعذر فحص فيسبوك؛ الفشل في قراءة المنشورات لا يثبت عدم وجود نسخة.
        seen = publish_dupe.recent_posts(cfg=cfg, log=log, **kw)
        if not seen.get("ok"):
            error = seen.get("error") or "تعذر التحقق من المنشورات السابقة"
            log("CAROUSEL: فحص منع التكرار فشل؛ النشر مرفوض احتياطيًا - %s" % error)
            out["publish"] = {"ok": False, "dry_run": False,
                              "error": {"message": "duplicate check unavailable",
                                        "detail": error}}
            out["slot_guard_error"] = slot_guard_key
            return out
        dup = publish_dupe.find_today_carousel(seen.get("posts"), photos=len(paths),
                                              marker=marker,
                                              base=KIND_MARKERS[kind],
                                              hour=hour)
        if dup:
            log("CAROUSEL: بوست موجود بالفعل - %s؛ تخطي فيسبوك وإنستجرام"
                % dup.get("id"))
            out["already_published"] = dup
            out["publish"] = {"ok": True, "dry_run": False, "skipped": True,
                              "post_id": dup.get("id"),
                              "permalink": dup.get("permalink_url"),
                              "error": None}
            return out
    report = publish_mod.facebook_album(job, paths, cfg=cfg, dry_run=dry_run,
                                        log=log, caption=job.get("quote_text"), **kw)
    out["publish"] = report
    if _ig_wanted(instagram, cfg, log=log):
        _ig_publish(out, job, paths, cfg, dry_run, image_urls, log, kw,
                    hour=hour)
    if not dry_run:
        ig_success = next((x for x in (out.get("instagram") or [])
                           if isinstance(x, dict) and x.get("ok")), None)
        fb_success = bool((report or {}).get("ok") and (report or {}).get("post_id"))
        # أي منصة أكدت النشر تقفل الموعد أمام المسار القديم. لو حفظ السجل فشل،
        # نوقف التشغيل برسالة واضحة بدل ما ندّعي إن الحماية اتسجلت.
        if fb_success or ig_success:
            saved_job = dict(job)
            saved_job["kind"] = slot_guard_key
            if fb_success:
                saved_job["fb_video_id"] = report.get("post_id")
            if ig_success:
                saved_job["ig_media_id"] = ig_success.get("media_id")
            saved = history.add(saved_job, custom=cfg)
            out["slot_guard_recorded"] = bool(saved)
            if not saved:
                error = "تم تأكيد النشر لكن تعذر حفظ قفل السلوت %s" % slot_guard_key
                log("CAROUSEL CRITICAL: %s" % error)
                # النشر حصل بالفعل؛ نُظهر فشل حفظ القفل كفشل تشغيل صريح مع
                # الاحتفاظ بمعرّفات النشر، حتى لا يبدو التشغيل نجاحًا كاملًا.
                out["publish"]["ok"] = False
                out["publish"]["published_but_unlocked"] = True
                out["publish"]["slot_guard_error"] = error
                out["publish"]["error"] = {"message": "published but slot lock was not persisted",
                                           "detail": error}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="carousel pipeline: slides + facebook album")
    ap.add_argument("--dry-run", action="store_true", help="اعمل الشرائح من غير نشر")
    ap.add_argument("--slides", type=int, default=DEFAULT_SLIDES)
    ap.add_argument("--title", default="")
    ap.add_argument("--line", action="append", default=[], help="نص شريحة (يتكرر)")
    ap.add_argument("--work", default="")
    ap.add_argument("--style", default="e",
                    help="e (آية + تفسير بخلفيات ميوز، الافتراضي) أو cards (الحِكم)")
    ap.add_argument("--verse", default="", help="الآية بستايل e، مثال 94:5")
    ap.add_argument("--adhkar", default="", metavar="CAT",
                    help="رقم تصنيف الأذكار: يبني كاروسيل أذكار بستايل e")
    ap.add_argument("--adhkar-count", type=int, default=6,
                    help="عدد الأذكار في الكاروسيل (افتراضي 6)")
    ap.add_argument("--instagram", action="store_true",
                    help="انشر كاروسيل إنستجرام كمان (محتاج --image-url لكل شريحة)")
    ap.add_argument("--force-republish", action="store_true",
                    help="امسح كاروسيل النهاردة (لو موجود) وانشر من جديد")
    ap.add_argument("--image-url", action="append", default=[],
                    help="رابط عام لشريحة، بنفس ترتيب الشرائح (يتكرر)")
    ap.add_argument("--slot-hour", default=os.environ.get("SLOT_HOUR", ""),
                    help="ساعة السلوت بتوقيت القاهرة (17 لسلوت 17:00) - "
                         "النوع والماركر بيتحددوا منها مش من وقت بدء التشغيل")
    args = ap.parse_args(argv)
    if not args.dry_run:
        _q = process_deletes()
        if _q:
            _ok = sum(1 for r in _q if r.get("ok"))
            print("RESULT: CAROUSEL DELETE-ONLY - %d/%d ok" % (_ok, len(_q)))
            print(today_line())
            return 0 if _ok == len(_q) else 1
    try:
        out = run(dry_run=args.dry_run, slides=args.slides, title=args.title,
                  lines=args.line, work=args.work or None, style=args.style,
                  verse=args.verse,
                  # False صريح كان بيمنع الافتراضي: None يعني قرر من الإعدادات
                  instagram=(True if args.instagram else None),
                  image_urls=args.image_url,
                  slot_hour=args.slot_hour,
                  force_republish=(args.force_republish
                                   or os.environ.get("CAROUSEL_FORCE_REPUBLISH") == "1"))
    except Exception as e:
        # الفشل لازم يبقى مقروء من صفحة الـrun نفسها: السبب مش exit code بس
        import traceback
        tb = traceback.format_exc()
        line = "RESULT: CAROUSEL FAILED - %s: %s" % (type(e).__name__, str(e)[:400])
        print(line)
        print(tb)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            try:
                with open(summary, "a", encoding="utf-8") as fh:
                    fh.write("\n```\n%s\n%s\n```\n" % (line, tb[-1500:]))
            except OSError:
                pass
        return 1
    write_result(out, log=print)
    if out.get("deleted") and (out.get("publish") or {}).get("ok"):
        print("RESULT: REPUBLISHED - %s - %s" % ((out["publish"] or {}).get("post_id"),
                                                 (out["publish"] or {}).get("permalink")))
    rep = out["publish"]
    print("RESULT: CAROUSEL %s - %d شريحة%s"
          % ("DRY RUN" if rep.get("dry_run") else ("PUBLISHED" if rep.get("ok") else "FAILED"),
             len(out["slides"]),
             (" - %s" % rep.get("post_id")) if rep.get("post_id") else ""))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
