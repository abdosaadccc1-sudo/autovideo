"""منفّذ جدول الأذكار. بيتشغّل من cron كل 5 دقايق.

  python -m autovideo.adhkar.auto                 ← ينفّذ المواعيد المستحقة دلوقتي
  python -m autovideo.adhkar.auto --test 1        ← يعمل فيديو لتصنيف 1 ويحفظه بس
  python -m autovideo.adhkar.auto --test 1 --fb   ← نفس الشيء + ينشر على فيسبوك
"""
import datetime
try:
    import fcntl
except ImportError:  # ويندوز
    from autovideo.compat import fcntl_shim as fcntl
import json
import os
import re
import subprocess
import sys
import time

from autovideo import childlog, config, history, notify, tiktok_pause
from autovideo.pipeline import dryrun
from autovideo.adhkar import library, publish as adhkar_publish
from autovideo.publish import instagram

LEDGER_FILE = os.path.join(config.BASE, "adhkar_done.json")
LOG_FILE = os.path.join(config.BASE, "adhkar.log")
STATE_FILE = os.path.join(config.BASE, ".adhkar_state.json")
LOCK_FILE = os.path.join(config.BASE, ".adhkar_lock")
OUT_DIR = config.adhkar_dir()

WINDOW_SECONDS = 1800      # الموعد بيتنفّذ لو عدّى عليه أقل من نص ساعة
COUNT_PER_SLOT = 1         # فيديو واحد لكل موعد (قرار المستخدم 2026-12-27)


def category_index(category=None, raw_path=None):
    """(index التصنيف، عدد التصنيفات): تصنيف غلط بيرجع للافتراضي مع سطر لوج."""
    data = library.raw(raw_path)
    total = len(data)
    if category is None:
        return (1 if total > 1 else 0), total
    try:
        index = int(category)
    except (TypeError, ValueError):
        index = -1
    if 0 <= index < total:
        return index, total
    fallback = 1 if total > 1 else 0
    log("ADHKAR: category %r out of range (%d categories) - using %d"
        % (category, total, fallback))
    return fallback, total


def _read_state(state_path):
    try:
        with open(state_path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_next_dhikr_ids(count=COUNT_PER_SLOT, raw_path=None, state_path=None,
                       category=None):
    """الأرقام اللي بعد آخر ذكر اتنشر **في نفس التصنيف**، بيلف على الأول.

    التصنيفات مختلفة الأحجام (تصنيف فيه 24 ذكر وتصنيف فيه 4)، فالدوران لازم
    يبقى جوّه التصنيف اللي بيتبني، وإلا بيطلب ذكر مش موجود.
    """
    state_path = state_path or STATE_FILE
    data = library.raw(raw_path)
    index, total = category_index(category, raw_path)
    cat = data[index] if data else {}
    all_ids = [str(x["id"]) for x in (cat.get("array") or []) if "id" in x]
    if not all_ids:
        return [], "0"

    state = _read_state(state_path)
    per_cat = state.get("by_cat") if isinstance(state.get("by_cat"), dict) else {}
    last_id = str(per_cat.get(str(index)) or "")
    if not last_id and index == 1:
        # توافق مع الحالة القديمة: كان فيه last_id واحد للتصنيف الافتراضي
        last_id = str(state.get("last_id") or "0")

    start = all_ids.index(last_id) + 1 if last_id in all_ids else 0
    selected = [all_ids[(start + i) % len(all_ids)] for i in range(count)]
    return selected, selected[-1] if selected else last_id


def save_state(last_id, state_path=None, category=None):
    """يحفظ آخر ذكر لكل تصنيف على حدة، وبيسيب last_id القديم زي ما هو.

    last_id القديم كان بيتحفظ من غير تصنيف، فالدوران في أي تصنيف غير
    الافتراضي كان بيرجع لأول ذكر كل مرة - وده سبب تكرار نفس الأذكار.
    دلوقتي كل تصنيف ليه موضعه، وlast_id بيتحدّث للتصنيف الافتراضي بس عشان
    اللوحة والنسخ القديمة تفضل شايفة نفس الموضع.
    """
    path = state_path or STATE_FILE
    state = _read_state(path)
    per_cat = state.get("by_cat") if isinstance(state.get("by_cat"), dict) else {}
    if category is not None:
        per_cat[str(category)] = str(last_id)
        state["by_cat"] = per_cat
    if category is None or str(category) == "1":
        state["last_id"] = str(last_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)


def log(m, log_file=None):
    line = "%s %s" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), m)
    print(line, flush=True)
    try:
        with open(log_file or LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


class UploadUncertain(Exception):
    """الرفع مش معروف إذا نجح ولا لأ؛ ما ينفعش نعيده من غير مراجعة."""


def category_name(cat, raw_path=None):
    """اسم التصنيف الحقيقي للعنوان.

    العنوان القديم كان مكتوب "أذكار النوم" لكل التصنيفات، فكان بيطلع غلط على
    أذكار الصباح والمساء وغيرهم.
    """
    try:
        name = str(library.raw(raw_path)[cat]["category"]).strip()
        # "None" نص حقيقي جاي من ملف فيه category فاضي، وكان بيطلع في عنوان
        # الفيديو وفي سطر السجل. الشكل ده مش اسم تصنيف.
        if name and name.lower() not in ("none", "null"):
            return name
    except Exception as e:
        log("⚠️ مش قادر أقرأ اسم التصنيف (%s): %s" % (type(e).__name__, str(e)[:120]))
    return "أذكار"


def _video_snapshot(out_dir):
    """Snapshot existing MP4 files so a previous run's output is never reused."""
    snapshot = {}
    if not os.path.isdir(out_dir):
        return snapshot
    for name in os.listdir(out_dir):
        if not name.lower().endswith(".mp4"):
            continue
        path = os.path.join(out_dir, name)
        try:
            stat = os.stat(path)
            snapshot[path] = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            continue
    return snapshot


def _latest_video(out_dir, previous=None):
    """Return only a new/changed MP4; never fall back to a stale prior artifact."""
    if not os.path.isdir(out_dir):
        return None
    vids = []
    for name in os.listdir(out_dir):
        if not name.lower().endswith(".mp4"):
            continue
        path = os.path.join(out_dir, name)
        try:
            stat = os.stat(path)
        except OSError:
            continue
        signature = (stat.st_mtime_ns, stat.st_size)
        if previous is not None and previous.get(path) == signature:
            continue
        vids.append((stat.st_mtime_ns, path))
    return max(vids)[1] if vids else None


def _title_for(category, dhikr_id, raw_path=None):
    """عنوان وصفي من نص الذكر نفسه بدل «الذكر N» اللي مبيقولش حاجة."""
    try:
        from . import short as _s
        raw = library.raw(raw_path)
        for c in raw:
            for it in (c.get("array") or []):
                if it.get("id") == dhikr_id:
                    words = _s.strip_alternates(it.get("text")).split()[:7]
                    if words:
                        # القوسين والرقم مش ذوق: vidIQ على القناة (٣٠ ديسمبر)
                        # قال إن قوسين = ١.٤× المشاهدات ورقم = ١.١×.
                        return ("%s (الذكر %s) - %s"
                                % (category, dhikr_id, " ".join(words))).strip()
    except Exception as e:  # العنوان مايوقفش البناء
        print("title fallback (%s)" % e)
    return "%s (الذكر %s) | أذكار المسلم" % (category, dhikr_id)


def run(cat, fb, save=True, dhikr=None, cfg=None, runner=subprocess.run,
        out_dir=None, raw_path=None, state_path=None):
    """ينفّذ موعد واحد: يجهّز الأذكار وينشرها حسب إعدادات config.json.

    TODO(سلوك متعمّد، مش نسيان): الوسيطين fb و save بيتم استلامهم وبيتم تجاهلهم
    تمامًا زي النسخة القديمة. النشر على فيسبوك بيتحدد من cfg["upload_facebook"]
    بس، والملف بيتحفظ على الجهاز دايمًا. اتسابوا زي ما هما عن قصد لحد ما
    المستخدم يقرر، وساعتها يتصلحوا في تغيير منفصل.
    """
    cfg = config.CFG if cfg is None else cfg
    # حزام أمان على مستوى السلوت: نفس موعد الأذكار مايتنفذش مرتين في نفس اليوم
    # (الـWorker وجدولة جيت هاب كانوا بيضربوا نفس الموعد). موعد تاني بيعدّي.
    slot_key = history.slot_key("adhkar")
    if history.published_today(slot_key):
        log("already published today, skipped (%s)" % slot_key)
        return
    category = category_name(cat, raw_path)
    # الإعدادات بتغلب الثابت، والثابت بيتحسب من config.adhkar_dir عند التحميل
    out_dir = out_dir or str((cfg or {}).get("adhkar_dir") or "").strip() or OUT_DIR
    # المجلد بيتعمل لو مش موجود: على runner مفيش ~/storage أصلًا
    os.makedirs(out_dir, exist_ok=True)
    dhikr_list, last_dhikr = (([int(dhikr)], None) if dhikr is not None
                              else get_next_dhikr_ids(COUNT_PER_SLOT, raw_path,
                                                      state_path, category=cat))
    if dhikr is None:
        log("ADHKAR: cat %d -> dhikrs %s" % (cat, ", ".join(str(d) for d in dhikr_list)))

    # تخطي ≠ فشل: كل منصة بتتسجل بنتيجتها الحقيقية عشان الملخص مايكدبش.
    outcome = {"yt_ok": 0, "yt_fail": 0, "fb_ok": 0, "fb_fail": 0, "fb_skip": 0,
               "ig_ok": 0, "ig_fail": 0, "tt_ok": 0, "tt_fail": 0}
    done_ids = []
    for dhikr in dhikr_list:
        print("\n▶️ جاري تجهيز الذكر رقم %s..." % dhikr)
        # الخرج محبوس (capture_output)، فلو العملية فشلت لازم يتطبع هنا،
        # وإلا السبب بيضيع واللوج بيقول "كود 1" وبس
        # Snapshot before build: _latest_video must never pick yesterday's MP4
        # when today's generator exits successfully without creating an artifact.
        previous_videos = _video_snapshot(out_dir)
        childlog.run_checked(
            [sys.executable, "-u", "-m", "autovideo.adhkar.reel_video",
             "--cat", str(cat), "--dhikr", str(dhikr), "--out", out_dir],
            label="reel_video cat %s dhikr %s" % (cat, dhikr),
            log=log, runner=runner, cwd=config.BASE)

        latest_video = _latest_video(out_dir, previous=previous_videos)
        if not latest_video:
            log("❌ لم ينتج التشغيل الحالي ملف MP4 جديدًا؛ تم منع نشر ملف قديم")
            continue
        done_ids.append(int(dhikr))

        title = _title_for(category, int(dhikr), raw_path)
        desc = "%s\n\n🎧 تلاوة عطرة | أذكار المسلم\n#أذكار #إسلام #قرآن #Shorts" % title

        published_ids = {}
        if cfg.get("upload_youtube"):
            yt_id = adhkar_publish.publish_youtube(latest_video, title, desc, log=log)
            if yt_id:
                outcome["yt_ok"] += 1
                published_ids["video_id"] = str(yt_id)
            else:
                outcome["yt_fail"] += 1

        if cfg.get("upload_instagram"):
            try:
                # إنستجرام: ريل بس (صيغة المستخدم). الستوري كانت بتتنشر هنا
                # واتشالت بقراره — مش مطلوبة.
                ig_result = instagram.upload_instagram_reel({}, latest_video, cfg)
                reel = bool(ig_result)
                print("✅ Instagram Reel uploaded!" if reel else "❌ Instagram Reel FAILED.")
                if reel:
                    outcome["ig_ok"] += 1
                    if isinstance(ig_result, str) and ig_result.strip():
                        published_ids["ig_media_id"] = ig_result.strip()
                else:
                    outcome["ig_fail"] += 1
            except Exception as e:
                outcome["ig_fail"] += 1
                log("❌ إنستجرام فشل (%s): %s" % (type(e).__name__, str(e)[:200]))

        fb_story = None
        if cfg.get("upload_facebook"):
            fb = adhkar_publish.publish_facebook(latest_video, title, desc, log=log)
            if fb == "skipped":
                outcome["fb_skip"] += 1
            elif fb:
                outcome["fb_ok"] += 1
                published_ids["fb_video_id"] = str(fb)
            else:
                outcome["fb_fail"] += 1
            # نتيجة الستوري بتتسجل في history.json بدل ما تضيع في اللوج:
            # ok / skipped: ... / failed: <stage>: <reason>. فشل الستوري
            # مايفشّلش السلوت، بس لازم يبان.
            story = {}
            try:
                adhkar_publish.upload_facebook_story(latest_video, cfg, log=log,
                                                     result=story)
            except Exception as e:
                story = {"ok": False, "stage": "exception",
                         "reason": "%s: %s" % (type(e).__name__, str(e)[:200])}
                log("❌ فيسبوك ستوري فشل (%s): %s" % (type(e).__name__, str(e)[:200]))
            fb_story = _story_line(story)

        # تيك توك: مسودة في الإنبوكس (inbox draft)، مش نشر تلقائي.
        # المستخدم هو اللي بينشرها قصة من التطبيق بنفسه.
        if cfg.get("upload_tiktok") and tiktok_pause.paused(log):
            pass
        elif cfg.get("upload_tiktok"):
            try:
                _tt_desc = os.path.join(config.BASE, "tiktok_desc.txt")
                with open(_tt_desc, "w", encoding="utf-8") as f:
                    f.write(desc)
                _r = runner([sys.executable, "-u",
                             os.path.join(config.BASE, "tiktok_upload.py"),
                             latest_video, _tt_desc], timeout=3600,
                            capture_output=True, text=True)
                _tt_out = ((getattr(_r, "stdout", "") or "") +
                           (getattr(_r, "stderr", "") or ""))
                _tt_match = re.search(r"publish_id:\s*(\S+)", _tt_out)
                _tt_id = _tt_match.group(1) if _tt_match else ""
                if getattr(_r, "returncode", 1) == 0 and _tt_id:
                    outcome["tt_ok"] += 1
                    published_ids["tiktok_done"] = True
                    published_ids["tiktok_draft_id"] = _tt_id
                    log("✅ تيك توك: مسودة في الإنبوكس publish_id=%s" % _tt_id)
                else:
                    outcome["tt_fail"] += 1
                    log("❌ تيك توك: المسودة فشلت (كود %s، publish_id=%s)" %
                        (getattr(_r, "returncode", "?"), _tt_id or "مفقود"))
            except Exception as e:
                outcome["tt_fail"] += 1
                log("❌ تيك توك: %s: %s" % (type(e).__name__, str(e)[:200]))

    # رقم الذكر اللي بيتحفظ ويتكتب في السجل: آخر ذكر اتعمل فعلاً. لو التشغيل
    # كان لذكر واحد بالاسم (--dhikr) فـ last_dhikr فاضي، وده اللي كان بيخلي
    # سطر السجل عنوانه "... - None".
    record_id = done_ids[-1] if done_ids else last_dhikr
    if record_id is not None:
        save_state(record_id, state_path, category=cat)
    published = outcome["yt_ok"] + outcome["fb_ok"] + outcome["ig_ok"]
    # سجل السلوت: هو اللي بيخلي حزام الأمان يعرف إن الموعد ده اتنفذ النهاردة.
    # بيتكتب بس لو حاجة اتنشرت فعلاً، عشان التشغيل اللي مابينشرش مايقفلش السلوت.
    if published:
        try:
            history.add({"kind": slot_key,
                         "title": "%s - الذكر %s" % (category, record_id),
                         "topic": category,
                         "hist_id": int(time.time() * 1000),
                         "fb_story": fb_story,
                         **published_ids},
                        want={"yt": bool(cfg.get("upload_youtube")),
                              "fb": bool(cfg.get("upload_facebook")),
                              "ig": bool(cfg.get("upload_instagram")),
                              "tt": tiktok_pause.wanted(cfg)},
                        custom={})
        except Exception as e:
            log("⚠️ فشل تسجيل الأذكار في السجل: %s" % str(e)[:120])
    title, line, landed = publish_verdict(outcome)
    if title:
        log(("⚠️ خلص بنشر جزئي: %s" if landed else "⚠️ خلص بفشل: %s") % line)
        try:
            notify.notify(title, line[:200], level="error")
        except Exception:
            pass
        # مفيش run أخضر من غير دليل نشر: لما مفيش أي منصة نشرت فعلًا، السلوت
        # لازم يبان فاشل (run أحمر) مش مجرد سطر في اللوج. النشر الجزئي بيفضل
        # أخضر لأنه دليل نشر موجود، والتنبيه بيوضّح اللي ناقص.
        if not landed:
            raise SystemExit(1)
    else:
        print("🎉 تم الانتهاء: %s" % line)


def _story_line(story):
    """نتيجة ستوري فيسبوك كنص واحد بيتسجل في السجل.

    ok / skipped: <السبب> / failed: <المرحلة>: <السبب>. مفيش محاولة = None.
    """
    if not story:
        return None
    if story.get("ok"):
        return "ok"
    why = str(story.get("reason") or "")
    if story.get("skipped"):
        return "skipped: " + (why or "مقفول بالإعداد")
    stage = str(story.get("stage") or "unknown")
    return "failed: " + (stage + ": " + why if why else stage)


def publish_verdict(outcome):
    """(عنوان التنبيه أو None، سطر التفاصيل، عدد اللي وصل) من عدّادات المنصات.

    العنوان بيفرّق بين تلات حالات: نجاح كامل (None)، نشر جزئي، وفشل كامل.
    «فشل النشر» كانت بتتبعت حتى لو ٣ من ٤ نجحوا، والرسالة كانت بتوصل غلط.

    تيك توك مسودة بتتحسب «وصل»: اللي بيتنشر هناك مسودة بيكمّلها المستخدم
    بنفسه، فنجاحها لوحدها مش فشل. لكنها مش بتتحسب في `published` اللي بيقفل
    السلوت، عشان السلوت مايتقفلش من غير نشر حقيقي.
    """
    parts = []
    if outcome["yt_ok"] or outcome["yt_fail"]:
        parts.append("يوتيوب %d/%d" % (outcome["yt_ok"], outcome["yt_ok"] + outcome["yt_fail"]))
    if outcome["fb_ok"] or outcome["fb_fail"]:
        parts.append("فيسبوك %d/%d" % (outcome["fb_ok"], outcome["fb_ok"] + outcome["fb_fail"]))
    if outcome["fb_skip"]:
        parts.append("فيسبوك SKIPPED ×%d (مقفول بالإعداد)" % outcome["fb_skip"])
    if outcome["ig_ok"] or outcome["ig_fail"]:
        parts.append("إنستجرام %d/%d" % (outcome["ig_ok"], outcome["ig_ok"] + outcome["ig_fail"]))
    if outcome["tt_ok"] or outcome["tt_fail"]:
        parts.append("تيك توك مسودة %d/%d" % (outcome["tt_ok"], outcome["tt_ok"] + outcome["tt_fail"]))
    line = "، ".join(parts) if parts else "مفيش منصة مطلوبة"
    landed = (outcome["yt_ok"] + outcome["fb_ok"] + outcome["ig_ok"]
              + outcome["tt_ok"])
    failed = (outcome["yt_fail"] + outcome["fb_fail"] + outcome["ig_fail"]
              + outcome["tt_fail"])
    if not failed:
        return None, line, landed
    if landed:
        return ("⚠️ أذكار: نُشر جزئيًا — %d نجح، %d فشل" % (landed, failed),
                line, landed)
    return "❌ أذكار: فشل النشر", line, landed


def _load_ledger():
    try:
        with open(LEDGER_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_ledger(done):
    tmp = LEDGER_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(done, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, LEDGER_FILE)


def due_slots(sched, now, done):
    """المواعيد المستحقة دلوقتي اللي لسه ما اتنفّذتش."""
    out = []
    for slot in sched.get("days", {}).get(str(now.weekday()), []):
        if not slot.get("on", True):
            continue
        h, m = [int(x) for x in slot["t"].split(":")]
        due = now.replace(hour=h, minute=m, second=0, microsecond=0)
        dhikr = slot.get("id")
        key = "%s|%s|%s" % (now.date(), slot["t"], slot["c"])
        if dhikr is not None:
            key += "|id=%s" % dhikr
        if 0 <= (now - due).total_seconds() <= WINDOW_SECONDS and key not in done:
            out.append((key, slot))
    return out


def main(argv=None, now=None, run_fn=None):
    a = sys.argv[1:] if argv is None else argv
    # --dry-run: الفيديو يتعمل والنشر يتقفل، من غير تعديل config.json
    dry = "--dry-run" in a
    a = [x for x in a if x != "--dry-run"]
    dry_cfg = dryrun.disable_publishing(config.CFG) if dry else None
    if dry:
        log("DRY RUN: publishing off")
    if a and a[0] == "--test":
        dhikr = None
        if "--dhikr" in a:
            i = a.index("--dhikr")
            if i + 1 < len(a):
                try:
                    dhikr = int(a[i + 1])
                except ValueError:
                    dhikr = None
        run(int(a[1]), "--fb" in a, True, dhikr=dhikr, cfg=dry_cfg)
        return 0

    # --cat: يغلب تصنيف الموعد للتشغيل ده بس، والمواعيد اللي بعده زي ما هي
    cat_override = None
    if "--cat" in a:
        i = a.index("--cat")
        if i + 1 < len(a):
            try:
                cat_override = int(a[i + 1])
            except ValueError:
                log("ADHKAR: --cat %r مش رقم - هكمّل بتصنيف الموعد" % (a[i + 1],))

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        return 0

    run_fn = run_fn or run
    s = library.load()
    now = now or datetime.datetime.now()
    done = _load_ledger()

    for key, slot in due_slots(s["sched"], now, done):
        dhikr = slot.get("id")
        done[key] = {"status": "running", "started_at": now.isoformat()}
        _save_ledger(done)
        try:
            # TODO(سلوك متعمّد، مش نسيان): sched["fb"] و sched["save"] بيتم
            # تمريرهم لـ run() وهناك بيتم تجاهلهم. يعني علامة فيسبوك لكل موعد
            # وعلامة الحفظ لكل موعد مش بيأثروا على حاجة، زي النسخة القديمة
            # بالظبط. يتصلحوا في تغيير منفصل بعد ما المستخدم يقرر.
            kwargs = {"dhikr": dhikr}
            if dry_cfg is not None:
                kwargs["cfg"] = dry_cfg
            cat = int(slot["c"]) if cat_override is None else cat_override
            if cat_override is not None and cat_override != int(slot["c"]):
                log("ADHKAR: --cat %d بدل تصنيف الموعد %s"
                    % (cat_override, slot.get("c")))
            run_fn(cat,
                   s["sched"]["fb"] if dhikr is None else False,
                   s["sched"]["save"] if dhikr is None else True,
                   **kwargs)
            done[key] = {"status": "success",
                         "finished_at": datetime.datetime.now().isoformat()}
            _save_ledger(done)
        except Exception as e:
            status = "uncertain" if isinstance(e, UploadUncertain) else "failed"
            done[key] = {"status": status,
                         "failed_at": datetime.datetime.now().isoformat(),
                         "error": str(e)[:300]}
            _save_ledger(done)
            log("فشل (%s): %s" % (status, str(e)[:150]))
            notify.notify("⚠️ أذكار ريلز فشل", str(e)[:100], level="error")
    return 0


if __name__ == "__main__":
    sys.exit(main())
