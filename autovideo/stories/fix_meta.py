"""تعديل بيانات حلقة منشورة: العنوان والوصف والغلاف، من غير إعادة نشر.

الحلقة الأولى اتنشرت بعنوان لاتيني (اسم الملف) لأن مانيفست الحلقة مكانش فيه
`title`، والغلاف اترسم بنفس النص. الملف ده بيصلّح المنشور القائم:
يوتيوب (snippet + الغلاف) وفيسبوك (title/description)، من نفس الـartifact.

    python -m autovideo.stories.fix_meta --mp4 art/x.mp4 \
        --title "أصحاب الأخدود | حكايات النور" \
        --lead "قصة أصحاب الأخدود كما وردت في صحيح مسلم" \
        --yt-id gtKo0No7Bnw --fb-id 2405761296909779
"""
import argparse
import pathlib
import sys

import requests

from autovideo import config

SERIES_LINE = "من سلسلة «حكايات النور» — قصص إسلامية قصيرة."
TAGS = "#حكايات_النور #قصص_إسلامية #shorts"


def build_description(lead, series=SERIES_LINE, tags=TAGS):
    """أول سطر عن الحلقة، بعده سطر السلسلة، وبعده الهاشتاجات. مفيش اسم ملف."""
    parts = [str(lead or "").strip(), str(series or "").strip(), str(tags or "").strip()]
    return "\n\n".join(p for p in parts if p)


def check_cover(path, log=print):
    """شروط يوتيوب للغلاف: صورة، 16:9، 1280x720 على الأقل، وأقل من 2MB."""
    import os
    size = os.path.getsize(path)
    if size > 2 * 1024 * 1024:
        raise SystemExit("::error::الغلاف أكبر من 2MB (%d بايت)" % size)
    try:
        from PIL import Image
        with Image.open(path) as im:
            width, height = im.size
            fmt = im.format
    except Exception as exc:
        raise SystemExit("::error::الغلاف مش صورة مقروءة: %s" % repr(exc)[:120])
    if width < 1280 or height < 720:
        raise SystemExit("::error::الغلاف أصغر من 1280x720 (%dx%d)" % (width, height))
    if abs((width / float(height)) - (16 / 9.0)) > 0.02:
        raise SystemExit("::error::نسبة الغلاف مش 16:9 (%dx%d)" % (width, height))
    log("COVER OK: %dx%d %s %d بايت" % (width, height, fmt, size))
    return path


def update_youtube(video_id, title, description, thumb=None, cfg=None, log=print):
    """يعدّل عنوان ووصف فيديو موجود. بيرجع True لو يوتيوب قبل التعديل."""
    from autovideo.publish import youtube as yt_mod
    cfg = config.CFG if cfg is None else cfg
    headers = yt_mod.yt_headers(cfg)
    got = requests.get("https://www.googleapis.com/youtube/v3/videos",
                       params={"part": "snippet", "id": video_id},
                       headers=headers, timeout=60)
    if got.status_code >= 400:
        raise SystemExit("::error::يوتيوب رفض قراءة الفيديو (%d): %s"
                         % (got.status_code, got.text[:300]))
    items = (got.json().get("items") or [])
    if not items:
        raise SystemExit("::error::مفيش فيديو بالمعرّف %s" % video_id)
    snip = items[0].get("snippet") or {}
    snippet = {"title": str(title)[:100], "description": str(description)[:5000],
               "categoryId": str(snip.get("categoryId") or "24")}
    for key in ("defaultLanguage", "defaultAudioLanguage"):
        if snip.get(key):
            snippet[key] = snip[key]
    r = requests.put("https://www.googleapis.com/youtube/v3/videos",
                     params={"part": "snippet"}, headers=headers,
                     json={"id": video_id, "snippet": snippet}, timeout=60)
    if r.status_code >= 400:
        raise SystemExit("::error::يوتيوب رفض تعديل العنوان (%d): %s"
                         % (r.status_code, r.text[:400]))
    log("YT META: %s -> %r" % (video_id, snippet["title"]))
    if thumb:
        ok = yt_mod.set_thumbnail({"title": title}, video_id, lambda _job: thumb,
                                  cfg=cfg)
        log("YT THUMB: %s" % ok)
    return True


def update_facebook(video_id, title, description, cfg=None, log=print):
    """يعدّل عنوان ووصف فيديو على صفحة فيسبوك. بيرجع True/False."""
    cfg = config.CFG if cfg is None else cfg
    token = str(cfg.get("fb_page_token") or "")
    if not token:
        raise SystemExit("::error::مفيش fb_page_token في الإعدادات")
    r = requests.post("https://graph.facebook.com/v20.0/%s" % video_id,
                      data={"title": str(title)[:200],
                            "description": str(description)[:5000],
                            "access_token": token}, timeout=60)
    ok = r.status_code < 400
    log("FB META: %s %s %s" % (video_id, r.status_code, r.text[:300]))
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp4", required=True, help="فيديو الحلقة من الـartifact")
    ap.add_argument("--title", required=True)
    ap.add_argument("--lead", default="", help="أول سطر في الوصف")
    ap.add_argument("--description-file", default="",
                    help="ملف فيه الكابشن النهائي بالحرف (يغلب --lead)")
    ap.add_argument("--yt-id", default="")
    ap.add_argument("--fb-id", default="")
    ap.add_argument("--thumb", default="",
                    help="صورة غلاف جاهزة على القرص (فاضي = منغيّرش الغلاف)")
    ap.add_argument("--cover-drive-id", default="",
                    help="ملف الغلاف في درايف (خاص) - بيتنزّل ويتحقق منه الأول")
    ap.add_argument("--cover-b64", default="",
                    help="ملف نصي فيه الغلاف base64 (بديل درايف)")
    ap.add_argument("--platforms", default="youtube,facebook")
    a = ap.parse_args(argv)
    mp4 = pathlib.Path(a.mp4)
    if not mp4.is_file():
        raise SystemExit("::error::مفيش ملف: %s" % mp4)
    if not any("\u0600" <= ch <= "\u06ff" for ch in a.title):
        raise SystemExit("::error::العنوان مش عربي: %r" % a.title[:80])
    if str(a.description_file or "").strip():
        path = pathlib.Path(a.description_file)
        if not path.is_file():
            raise SystemExit("::error::مفيش ملف كابشن: %s" % path)
        description = path.read_text(encoding="utf-8").strip()
    else:
        description = build_description(a.lead)
    if not description:
        raise SystemExit("::error::مفيش وصف/كابشن")
    platforms = [p.strip() for p in a.platforms.split(",") if p.strip()]
    out = {}
    thumb = None
    if str(a.cover_b64 or "").strip():
        import base64
        src = pathlib.Path(a.cover_b64)
        if not src.is_file():
            raise SystemExit("::error::مفيش ملف غلاف base64: %s" % src)
        cover_path = pathlib.Path("work/fix/cover.jpg")
        cover_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            cover_path.write_bytes(base64.b64decode(src.read_text(encoding="ascii")))
        except Exception as exc:
            raise SystemExit("::error::ملف الغلاف base64 مش صالح: %s" % repr(exc)[:120])
        thumb = check_cover(str(cover_path))
    if str(a.cover_drive_id or "").strip():
        from autovideo.publish import drive as drive_mod
        cover_path = pathlib.Path("work/fix/cover.jpg")
        cover_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            drive_mod.download(a.cover_drive_id, str(out), cfg=config.CFG)
        except Exception as exc:
            raise SystemExit("::error::مش قادر أنزّل الغلاف من درايف: %s"
                             % repr(exc)[:160])
        thumb = check_cover(str(cover_path))
    if "youtube" in platforms:
        if str(a.thumb or "").strip():
            thumb = str(a.thumb)
            if not pathlib.Path(thumb).is_file():
                raise SystemExit("::error::مفيش صورة غلاف: %s" % thumb)
            print("THUMB: %s (%d بايت)"
                  % (thumb, pathlib.Path(thumb).stat().st_size), flush=True)
        if not a.yt_id:
            raise SystemExit("::error::محتاج --yt-id")
        out["youtube"] = update_youtube(a.yt_id, a.title, description, thumb=thumb)
    if "facebook" in platforms:
        if not a.fb_id:
            raise SystemExit("::error::محتاج --fb-id")
        out["facebook"] = update_facebook(a.fb_id, a.title, description)
    print("FIX RESULT: %s" % out, flush=True)
    return 0 if all(bool(v) for v in out.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
