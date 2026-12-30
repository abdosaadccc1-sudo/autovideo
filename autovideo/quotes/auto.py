"""منفّذ الحكمة المجدولة: يولّد حكمة، يرسمها، ينشرها، ويسجلها في history.json."""
try:
    import fcntl
except ImportError:  # ويندوز
    from autovideo.compat import fcntl_shim as fcntl
import json
import os
import time

from autovideo import config, history, notify
from autovideo.media import brand
from autovideo.publish import facebook, instagram, ig_photo
from autovideo.quotes import gen

LOCK_FILE = os.path.join(config.BASE, ".quote_lock")
TOPIC = "الحياة والنجاح والصبر"
HIST_KEEP = 300


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def _record(rec, path=None):
    """يضيف الحكمة للسجل. الفشل بيتكتب في اللوج ومش بيوقف العملية."""
    path = path or history.HIST_FILE
    try:
        hist = history.load(path)
    except Exception:
        hist = []
    hist.append(rec)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(hist[-HIST_KEEP:], f, ensure_ascii=False)
    os.replace(tmp, path)


def main(cfg=None, http=None, runner=None, now=None, hist_path=None, work_dir=None,
         lock_path=None):
    """بيرجع 0 لو نجح، 1 لو فشل النشر أو الرسم."""
    cfg = config.CFG if cfg is None else cfg
    # حزام أمان على مستوى السلوت: نفس موعد الحكمة مايتنفذش مرتين في نفس اليوم.
    slot_key = history.slot_key("quotes")
    if history.published_today(slot_key, path=hist_path):
        log("already published today, skipped (%s)" % slot_key)
        return 0
    lock_path = lock_path or LOCK_FILE
    try:
        lock = open(lock_path, "w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("⚠️ فيه عملية توليد حكم شغالة بالفعل.")
        return 0

    log("⏳ جاري توليد الحكمة...")
    quote = gen._get_quote(TOPIC, cfg, http) if http else gen._get_quote(TOPIC, cfg)
    log("📝 الحكمة: %s" % quote)

    out_dir = work_dir or gen.WORK
    os.makedirs(out_dir, exist_ok=True)
    img_path = os.path.join(out_dir, "quote_%d.jpg" % int((now or time.time())))

    log("🎨 جاري رسم الصورة...")
    try:
        gen.make_image(quote, img_path)
    except Exception as e:
        log("❌ فشل رسم الصورة: %s" % e)
        try:
            notify.notify("❌ فشل رسم الحكمة", str(e)[:200], level="error")
        except Exception:
            pass
        return 1

    try:
        brand.stamp(img_path)
    except Exception as e:
        log("⚠️ فشل ختم الهوية: %s" % e)

    job = {"quote_text": quote, "title": "حكمة اليوم"}
    fb_ok = ig_ok = False

    if cfg.get("upload_facebook"):
        log("📤 جاري الرفع على فيسبوك...")
        fb_ok = bool(facebook.upload_facebook_photo(job, img_path, cfg=cfg, route="quotes"))

    ig_skip = ""
    if cfg.get("upload_instagram"):
        # كانت هنا تخطية ثابتة بحجة إن مفيش استضافة بتقبل السيرفر. الحجة بقت
        # قديمة: بقى فيه فرع شرائح في نفس الريبو بيرجّع رابط raw عام، فبننشر
        # فعلاً. لو فشل، الفشل بيتسجل ويحمر التشغيل بدل ما يتخطى في صمت.
        log("📤 جاري الرفع على إنستجرام...")
        ig_ok = bool(ig_photo.publish_photo(job, img_path, cfg=cfg)[0])
        if not ig_ok:
            log("❌ إنستجرام: صورة الحكمة ما اتنشرتش")

    rec = {
        "id": int((now or time.time()) * 1000),
        "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(now) if now else time.localtime()),
        "title": "حكمة: %s..." % quote[:30],
        "topic": "حكمة وأقوال",
        "type": "quote",
        "kind": slot_key if (fb_ok or ig_ok) else None,
        "image_path": img_path,
        "fb": "ok" if fb_ok else None,
        "ig": "skipped" if ig_skip else ("ok" if ig_ok else None),
        "want": {"fb": cfg.get("upload_facebook", False),
                 "ig": cfg.get("upload_instagram", False)},
        "saved": img_path,
    }
    try:
        _record(rec, hist_path)
        log("✅ تم تسجيل الحكمة في السجل.")
    except Exception as e:
        log("⚠️ فشل تسجيل الحكمة في السجل: %s" % e)

    failed = []
    if cfg.get("upload_facebook") and not fb_ok:
        failed.append("فيسبوك")
    if cfg.get("upload_instagram") and not ig_skip and not ig_ok:
        failed.append("إنستجرام")
    if failed:
        log("❌ فشل النشر على: " + " + ".join(failed))
        try:
            notify.notify("❌ فشل نشر الحكمة", "فشل على: " + " + ".join(failed), level="error")
        except Exception:
            pass
        return 1
    log("✅ تمت العملية بنجاح.")
    return 0


if __name__ == "__main__":
    import sys
    # --dry-run: الحكمة تتعمل والنشر يتقفل (أعلام النشر في config.json)
    if "--dry-run" in sys.argv[1:]:
        from autovideo.pipeline import dryrun
        sys.exit(main(cfg=dryrun.disable_publishing()))
    sys.exit(main())
