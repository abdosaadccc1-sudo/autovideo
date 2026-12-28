"""مرحلتين لكل موعد مجدول: تجهيز قبل النشر بعشر ساعات، ونشر في المعاد.

المستخدم طلب الشكل ده بنفسه (٢٧ ديسمبر ٢٠٢٦):

1. كل موعد مجدول الفيديو بتاعه يتجهّز ويتعمل قبل المعاد بـ١٠ ساعات.
2. وقت التجهيز بيوصل له إشعار إن الفيديو جاهز + لينك يتفرج عليه.
3. لو قال «عدّل» قبل المعاد، التعديل بيتنفذ وتتعمل نسخة جديدة (revision أعلى)
   وتتنشر هي.
4. لو ما قالش حاجة، بينشر تلقائي في المعاد من غير أي انتظار لموافقة.
5. لو التجهيز فشل، الموعد ماينشرش نسخة ناقصة، ويتبعت تنبيه قبل المعاد.

السجل: ملف JSON لكل موعد في prep/<تاريخ النشر>-<السلوت>.json، بيتكتب في
تشغيل التجهيز وبيتقرا في تشغيل النشر. أعلى revision هو اللي يحكم: نسخة تانية
فشلت مابترجعش للنسخة الأولى اللي المستخدم رفضها.

الملف ده مابيولّدش فيديو ومابيعدّلش حاجة في البناء: بيقرا الحالة اللي البناء
سابها، ويقرر «جاهز» أو «مش جاهز» بأساب معروفة، والنشر بيستخدم نفس مسار الرفع
اللي البناء بيستخدمه (_upload_all) عشان المنصات تفضل هي هي.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # fallback للبيئات اللي مافيهاش tzdata
    CAIRO = timezone(timedelta(hours=2))

from autovideo import config

SCHEMA = 1
RECORDS_DIR = "prep"
MIN_BYTES = 100 * 1024          # أقل من كده مش فيديو
EARLY_TOLERANCE = timedelta(hours=1)   # نشر قبل المعاد بساعة مسموح (تشغيل بدري)
LATE_TOLERANCE = timedelta(hours=6)    # بعده بـ٦ ساعات لسه معاد النهاردة


class Refused(Exception):
    """الرفع اترفض قبل ما يبدأ: السجل أو الحالة أو الملف مش مطابقين."""


# ---------- المواعيد ----------

def parse_publish_at(value):
    """"2026-12-28 08:30" أو ISO -> datetime بتوقيت القاهرة. فاضي = None."""
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace(" ", "T")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CAIRO)
    return dt


def publish_at_iso(value):
    dt = parse_publish_at(value)
    return dt.isoformat() if dt else ""


def now_cairo():
    """الوقت الحالي بتوقيت القاهرة مع قواعد التوقيت الصيفي من IANA tzdata."""
    return datetime.now(CAIRO)


def _stamp(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S%z")


# ---------- السجل ----------

def records_dir(base=None):
    return os.path.join(base or config.BASE, RECORDS_DIR)


def record_path(slot, publish_at, base=None):
    dt = parse_publish_at(publish_at)
    day = dt.strftime("%Y-%m-%d") if dt else "no-date"
    safe = "".join(c for c in str(slot or "slot") if c.isalnum() or c in "-_") or "slot"
    return os.path.join(records_dir(base), "%s-%s.json" % (day, safe))


def write_record(rec, base=None, log=print):
    """يكتب السجل ذريًا ويرجعه. المسار جوّه الريبو عشان يتدفع مع الحالة."""
    path = record_path(rec.get("slot"), rec.get("publish_at"), base)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    log("PREP: السجل %s (%s)" % (os.path.relpath(path, base or config.BASE),
                                 rec.get("status")))
    return path


def load_record(path):
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if not isinstance(rec, dict):
        raise Refused("سجل التجهيز مش object: %s" % path)
    return rec


def all_records(slot, publish_at, base=None):
    """كل سجلات نفس السلوت ونفس المعاد، الأحدث revision الأول."""
    dt = parse_publish_at(publish_at)
    day = dt.strftime("%Y-%m-%d") if dt else None
    folder = records_dir(base)
    out = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    for name in names:
        if not name.endswith(".json"):
            continue
        if day and not name.startswith(day + "-"):
            continue
        try:
            rec = load_record(os.path.join(folder, name))
        except Exception:
            continue
        if str(rec.get("slot") or "") != str(slot):
            continue
        if publish_at_iso(rec.get("publish_at")) != publish_at_iso(publish_at):
            continue
        out.append(rec)
    out.sort(key=lambda r: (int(r.get("revision") or 0), str(r.get("prep_at") or "")))
    return out


def latest(slot, publish_at, base=None):
    recs = all_records(slot, publish_at, base)
    return recs[-1] if recs else None


# ---------- الجاهزية ----------

# بادئة مشكلة فحص الحقائق في problems. الحالة بتتسمى unchecked لما دي تكون
# المشكلة الوحيدة: الفيديو اتبني كامل، بس النص مااتدققش. البوابة تفضل قافلة
# (gate بيقبل ready بس)، والسجل بيقول الحقيقة بدل ما يقول failed.
UNCHECKED_PREFIX = "فحص الحقائق اتخطى"

# الحالة اللي معناها: الفيديو اتبنى، والنص مااتدققش لأن الفحص نفسه ما اشتغلش
# (كوتة موديلات أو شبكة). دي مش فشل محتوى: البوابة لسه قافلة، والفحص بيتعاد
# تلقائي وقت النشر (retry_check) - ولو عدّى، السجل يبقى ready وينشر.
PENDING_CHECK = "unchecked"


def _is_unchecked(problem):
    return str(problem or "").startswith(UNCHECKED_PREFIX)


def _is_pending(status):
    return str(status or "") in (PENDING_CHECK, "unchecked")


def status_for(problems):
    """ready / pending_check / failed من قايمة المشاكل."""
    problems = list(problems or [])
    if not problems:
        return "ready"
    if all(_is_unchecked(p) for p in problems):
        return PENDING_CHECK
    return "failed"


def readiness(job, video_path, cfg=None):
    """قايمة الأسباب اللي تمنع النشر. فاضية = الفيديو جاهز ويتنشر.

    الشروط دي هي نفس بوابات البناء نفسها (final متسجل، فحص الحقائق ماعداش،
    مفيش صوت بديل، مفيش رفع غير مؤكد)، مقروءة من الحالة بعد ما البناء يخلص.
    """
    from autovideo import state as state_mod
    problems = []
    job = job if isinstance(job, dict) else {}
    if not job:
        problems.append("مفيش مهمة في الحالة - البناء ماسابش job")
    else:
        if not str(job.get("title") or "").strip():
            problems.append("المهمة من غير عنوان")
        if not job.get("final"):
            problems.append("الفيديو ما اكتملش (final مش متسجل في الحالة)")
        for key, name in (("video_id", "يوتيوب"), ("fb_video_id", "فيسبوك"),
                          ("ig_media_id", "إنستجرام")):
            if job.get(key):
                problems.append("اتنشر قبل كده على %s (%s)" % (name, job.get(key)))
        if job.get("tiktok_done"):
            problems.append("اترفع قبل كده على تيك توك")
        if job.get("fact_check_skipped"):
            problems.append("فحص الحقائق اتخطى: %s"
                            % str(job.get("fact_check_skipped"))[:120])
        if state_mod.has_uncertain_upload(job):
            problems.append("فيه علامة رفع غير مؤكد من تشغيل سابق")
        mixed = []
        try:
            from autovideo.pipeline import build as build_mod
            mixed = build_mod.mixed_voice_scenes(job)
        except Exception:
            mixed = [i + 1 for i, sc in enumerate(job.get("scenes") or [])
                     if isinstance(sc, dict) and sc.get("voice_fallback")]
        if mixed:
            problems.append("مشاهد بصوت بديل: %s"
                            % ", ".join(str(i) for i in mixed))
    if not video_path or not os.path.isfile(video_path):
        problems.append("ملف الفيديو مش موجود: %s" % (video_path or "-"))
    else:
        size = os.path.getsize(video_path)
        if size < MIN_BYTES:
            problems.append("ملف الفيديو صغير أوي: %d bytes" % size)
    return problems


def retry_fact_check(job, cfg=None, log=print):
    """محاولة واحدة رخيصة لإعادة فحص الحقائق وقت التجهيز.

    الكوتة لما بتخلص، البناء بيكمّل بسكربت جاهز وبيسجل fact_check_skipped،
    والتجهيز بيتقفل. هنا بنحاول مرة واحدة بس (مفيش لوب انتظار): لو الكوتة
    رجعت والفحص عدّى، العلامة تتشال والسجل يبقى ready؛ لو لسه خلصانة،
    السجل يمشي unchecked على طول. بيرجع True لو العلامة اتشالت.
    """
    if not (job or {}).get("fact_check_skipped"):
        return False
    try:
        from autovideo.script import factcheck as fc
        from autovideo.script import writer as writer_mod
    except Exception as e:                      # استيراد ناقص = من غير محاولة
        log("PREP fact-check retry: unavailable (%r)" % (e,))
        return False
    data = {"title": job.get("title") or "", "topic": job.get("topic") or "",
            "scenes": [dict(sc) for sc in (job.get("scenes") or [])
                       if isinstance(sc, dict)]}
    try:
        fc.fact_check2(data, writer_mod.gemini, cfg=cfg or config.CFG)
    except Exception as e:                      # كوتة أو أي عطل: مفيش انتظار
        log("PREP fact-check retry: skipped (%s: %s)"
            % (type(e).__name__, str(e)[:160]))
        return False
    if data.get("fact_check_skipped"):
        log("PREP fact-check retry: still unchecked - %s"
            % str(data.get("fact_check_skipped"))[:160])
        return False
    job.pop("fact_check_skipped", None)
    log("PREP fact-check retry: passed on one attempt - the record can be ready")
    return True


def build_record(slot, publish_at, revision=1, run_id="", job=None,
                 video_path=None, base=None, edit_note="", log=print):
    """يبني السجل من الحالة الحالية. status = ready أو failed + الأسباب."""
    job = job if isinstance(job, dict) else {}
    problems = readiness(job, video_path)
    rec = {
        "schema": SCHEMA,
        "slot": str(slot),
        "publish_at": str(publish_at),
        "publish_at_iso": publish_at_iso(publish_at),
        "revision": int(revision or 1),
        "run_id": str(run_id or ""),
        "prep_at": _stamp(now_cairo()),
        "title": str(job.get("title") or ""),
        "topic": str(job.get("topic") or ""),
        "duration_secs": job.get("duration"),
        "video_bytes": (os.path.getsize(video_path)
                        if video_path and os.path.isfile(video_path) else 0),
        "drive_link": str(job.get("drive_file") or ""),
        # سبب فشل الرفع على درايف بالنص، عشان السجل مايقولش failed من غير تفسير
        "drive_error": str(job.get("drive_error") or ""),
        "status": status_for(problems),
        "problems": problems,
        "edit_note": str(edit_note or ""),
        "published": None,
    }
    dt = parse_publish_at(publish_at)
    if dt:
        rec["lead_hours"] = round(
            (dt - now_cairo()).total_seconds() / 3600.0, 2)
    return rec


# ---------- إعادة الفحص والتقرير ----------

def retry_check(rec, base=None, log=print):
    """يعيد فحص الحقائق لسجل pending_check قبل ما البوابة تقرر.

    الفيديو بيتبني والنص مايتدققش لما كوتة الموديلات تخلص أو الشبكة تقع. ده
    مش فشل محتوى: بنرجّع الـjob من commit الحالة، وبنعيد الفحص (المزوّدين
    بالترتيب وبعدهم التدقيق المحلي من غير موديل)، ولو عدّى السجل يبقى ready
    ويتنشر في المعاد بدل ما يضيع.
    """
    if not _is_pending((rec or {}).get("status")):
        return rec
    base = base or config.BASE
    sha = state_sha_for_run((rec or {}).get("run_id"), base=base)
    if not sha:
        log("PREP RETRY: مفيش commit حالة للتشغيل %s" % rec.get("run_id"))
        return rec
    try:
        job = restore_job(sha, base=base, log=log)
    except Refused as e:
        log("PREP RETRY: مش قادر أرجّع الحالة (%s)" % str(e)[:160])
        return rec
    if not retry_fact_check(job, log=log):
        log("PREP RETRY: الفحص لسه مش متاح - السجل يفضل %s" % rec.get("status"))
        return rec
    rec = dict(rec)
    rec["problems"] = [x for x in (rec.get("problems") or [])
                       if not _is_unchecked(x)]
    rec["status"] = status_for(rec["problems"])
    rec["check_retry"] = {"at": _stamp(now_cairo()), "passed": True}
    write_record(rec, base=base, log=log)
    log("PREP RETRY: الفحص عدّى - السجل بقى %s" % rec["status"])
    return rec


def clear_skip_flag(base=None, log=print):
    """يشيل علامة فحص الحقائق من الحالة المسترجعة بعد ما الفحص يعدّي."""
    from autovideo import state as state_mod
    base = base or config.BASE
    path = os.path.join(base, "state.json")
    try:
        st = state_mod.load(path)
    except Exception as e:
        log("PREP: الحالة مقروش (%r)" % (e,))
        return False
    job = (st or {}).get("job") or {}
    if not job.get("fact_check_skipped"):
        return False
    job.pop("fact_check_skipped", None)
    st["job"] = job
    state_mod.save(st, path)
    log("PREP PUBLISH: علامة فحص الحقائق اتشالت - الفحص عدّى في البوابة")
    return True


def unpublished_report(base=None, log=print):
    """تقرير واحد: كل فيديو اتبنى ومااتنشرش، حالته وسببه.

    عشان ما يبقاش فيه فيديو بيتبني ويختفي: أي سجل مش منشور بيطلع في اللوج
    بسطر واحد في كل مرة البوابة تقف.
    """
    base = base or config.BASE
    folder = records_dir(base)
    rows = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return rows
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            rec = load_record(os.path.join(folder, name))
        except Exception:
            continue
        if rec.get("published"):
            continue
        rows.append("%s %s [%s] %s - %s"
                    % (rec.get("publish_at"), rec.get("slot"),
                       rec.get("status"), str(rec.get("title") or "")[:50],
                       "; ".join(str(x) for x in (rec.get("problems") or []))[:150]))
    if rows:
        log("UNPUBLISHED REPORT: %d فيديو متبني ومااتنشرش" % len(rows))
        for r in rows:
            log("  - " + r)
    else:
        log("UNPUBLISHED REPORT: مفيش فيديو متبني ومااتنشرش")
    return rows


# ---------- البوابة ----------

def gate(slot, publish_at, base=None, now=None, video_path=None):
    """(ننشر؟، السبب، السجل). البوابة دي هي كل شرط النشر في المعاد.

    مفيش سجل = مفيش تجهيز = مفيش نشر. أعلى revision هو اللي بيحكم، ومابنرجعش
    لنسخة أقدم لو الأعلى فشلت: المستخدم رفض الأقدم فعلاً.
    """
    rec = latest(slot, publish_at, base)
    if rec is None:
        return False, "مفيش سجل تجهيز للمعاد ده (%s)" % str(publish_at or "-"), None
    rev = rec.get("revision")
    if str(rec.get("status")) != "ready":
        why = "; ".join(str(p) for p in (rec.get("problems") or [])) or "من غير سبب مسجل"
        if _is_pending(rec.get("status")):
            # الفيديو اتبنى كامل والنص بس مااتدققش: «فشل» هنا مضللة.
            return False, ("التجهيز نسخة %s: النص مااتدققش (فحص الحقائق اتخطى): %s"
                           % (rev, why[:300])), rec
        return False, "التجهيز نسخة %s فشل: %s" % (rev, why[:300]), rec
    # «اتنشر» معناها معرّف منصة حقيقي. نشر بمعرّفات فاضية (حصل ٢٧ ديسمبر:
    # الوظيفة عدّت من غير رفع) مش نشر، والموعد لازم يرجع قابل للنشر.
    prev = rec.get("published") or {}
    if prev and (prev.get("video_id") or prev.get("fb_video_id")
                 or prev.get("ig_media_id")):
        return False, "اتنشر خلاص (%s)" % (prev.get("at") or ""), rec
    if not rec.get("run_id"):
        return False, "السجل مالوش رقم تشغيل", rec
    dt = parse_publish_at(publish_at)
    if dt is not None:
        now = now or now_cairo()
        if now < dt - EARLY_TOLERANCE:
            return False, ("بدري على المعاد: فاضل %.1f ساعة"
                           % ((dt - now).total_seconds() / 3600.0)), rec
        # catch-up: قرار المستخدم (٢٧ ديسمبر ٢٠٢٦) «أي حاجة عدّى معادها تتنشر».
        # الموعد الفايت بيتنشر حالًا لما البوابة تشتغل، بدل ما يضيع اليوم كله.
        if now > dt + LATE_TOLERANCE:
            late_h = (now - dt).total_seconds() / 3600.0
            rec = dict(rec)
            rec["catch_up"] = {"at": _stamp(now), "late_hours": round(late_h, 2)}
    if video_path and not os.path.isfile(video_path):
        return False, "الفيديو مش موجود في الـartifact: %s" % video_path, rec
    return True, "", rec


def state_sha_for_run(run_id, base=None):
    """commit الحالة اللي اتعمل في تشغيل التجهيز (رسالته "state: run <id>")."""
    base = base or config.BASE
    if not run_id:
        return ""
    try:
        r = subprocess.run(
            ["git", "log", "--all", "-1", "--format=%H",
             "--grep", "state: run %s" % run_id],
            cwd=base, capture_output=True, text=True, timeout=60)
    except Exception:
        return ""
    if r.returncode != 0:
        return ""
    return (r.stdout or "").strip().splitlines()[0] if r.stdout.strip() else ""


# ---------- استرجاع الحالة ----------

def restore_job(sha, base=None, log=print):
    """يرجّع job الفيديو من commit التجهيز جوّه الحالة الحالية.

    مابنستبدلش state.json كله: بين المعاد والتجهيز ممكن تشغيل تاني يكتب
    attempted_topics أو سرعة القراءة، وضياعهم بيخلي الفيديو الجاي يكرر موضوع.
    اللي بيتغير هو الـjob بس - وهو اللي بيتنشر.
    """
    from autovideo import state as state_mod
    base = base or config.BASE
    path = os.path.join(base, "state.json")
    try:
        r = subprocess.run(["git", "show", "%s:state.json" % sha], cwd=base,
                           capture_output=True, text=True, timeout=60)
    except Exception as e:
        raise Refused("git show فشل: %r" % (e,))
    if r.returncode != 0:
        raise Refused("مفيش state.json في %s" % sha)
    try:
        prev = json.loads(r.stdout or "{}")
    except ValueError:
        raise Refused("state.json في %s مش JSON" % sha)
    job = (prev or {}).get("job")
    if not isinstance(job, dict) or not job:
        raise Refused("مفيش job في حالة %s" % sha)
    cur = state_mod.load(path)
    old_title = str(((cur or {}).get("job") or {}).get("title") or "")
    if old_title and old_title != str(job.get("title") or ""):
        log("PREP RESTORE: بستبدل مهمة %r بمهمة التجهيز %r"
            % (old_title[:40], str(job.get("title") or "")[:40]))
    cur["job"] = job
    state_mod.save(cur, path)
    log("PREP RESTORE: job من %s - %s" % (sha[:10], str(job.get("title"))[:60]))
    return job


# ---------- النشر ----------

IG_MAX_SECS = 60          # إنستجرام عند المستخدم مابينشرش فيديو أطول من ٦٠ ثانية


def _ig_by_duration(job, log=print):
    """إنستجرام حسب المدة: ≤ ٦٠ ثانية ينشر، أطول يتخطى بسطر واضح في السجل.

    قرار المستخدم (١٤ ديسمبر ٢٠٢٦): الفيديو الطويل يتخطى إنستجرام، مش يتقص.
    """
    try:
        dur = float((job or {}).get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    allow = bool(dur and dur <= IG_MAX_SECS)
    try:
        from autovideo import config as _cfg
        cs = getattr(_cfg, "CUSTOM_CFG", None)
        if isinstance(cs, dict):
            cs["upload_instagram"] = allow
    except Exception as e:
        log("PREP PUBLISH: مش قادر أظبط إنستجرام (%r)" % (e,))
    if allow:
        log("PREP PUBLISH: إنستجرام مفتوح (المدة %.0fs ≤ %ds)" % (dur, IG_MAX_SECS))
    else:
        log("PREP PUBLISH: Instagram skipped - المدة %.0fs أطول من %ds"
            % (dur, IG_MAX_SECS))
    return allow


def publish_prepared(rec, video_path, base=None, cfg=None, log=print):
    """ينشر الفيديو الجاهز على المنصات المطلوبة. بيرجع job بعد النشر.

    نفس مسار الرفع اللي البناء بيستخدمه، فالمعرّفات والعلامات والسجل هي هي.
    """
    from autovideo import state as state_mod
    from autovideo.pipeline import build as build_mod
    from autovideo.pipeline import job as job_mod
    from autovideo import history as history_mod

    base = base or config.BASE
    cfg = config.CFG if cfg is None else cfg
    st = state_mod.load(os.path.join(base, "state.json"))
    job = st.get("job") or {}
    problems = readiness(job, video_path, cfg)
    if problems:
        raise Refused("; ".join(problems))

    slot_key = history_mod.slot_key("video")
    prev = (rec or {}).get("published") or {}
    really_published = bool(prev.get("video_id") or prev.get("fb_video_id")
                            or prev.get("ig_media_id"))
    if history_mod.published_today(slot_key) and really_published:
        raise Refused("السلوت %s اتنشر النهاردة خلاص" % slot_key)

    do_upload, unchecked = build_mod.publish_gate(job, True)
    if not do_upload:
        raise Refused("بوابة النشر قافلة: فحص الحقائق اتخطى")

    # مهمة التجهيز بتتسجل فيها required_uploads كلها false (prep = مفيش رفع)،
    # ولو سيبناها النشر بيعدّي من غير أي رفع ويسجّل published بمعرّفات فاضية.
    job.pop("required_uploads", None)
    _ig_by_duration(job, log)
    required = job_mod.delivery_policy(job, config.CUSTOM_CFG)
    hooks = build_mod.Hooks()
    job["kind"] = slot_key
    log("PREP PUBLISH: %s (%d bytes) - %s"
        % (video_path, os.path.getsize(video_path), str(job.get("title"))[:70]))
    build_mod._upload_all(job, required, video_path, st, cfg, hooks)
    build_mod.skip_disabled(required)

    if not (job.get("video_id") or job.get("fb_video_id")
            or job.get("ig_media_id")):
        raise Refused("مفيش أي منصة اترفع عليها الفيديو - مش هيتسجل published")
    platforms_ok = state_mod.platform_complete(job, required)
    uncertain = state_mod.has_uncertain_upload(job)
    if not platforms_ok or uncertain:
        job["uploaded"] = False
        state_mod.save(st)
        raise Refused("نشر ناقص: platforms_ok=%s uncertain=%s"
                      % (platforms_ok, uncertain))

    job["uploaded"] = True
    job["history_pending"] = True
    state_mod.save(st)
    if not history_mod.add(job):
        state_mod.save(st)
        raise Refused("فشل حفظ history.json")
    state_mod.save(st)
    log("PREP PUBLISH: تم - yt=%s fb=%s tt=%s ig=%s"
        % (job.get("video_id") or "skip", job.get("fb_video_id") or "skip",
           bool(job.get("tiktok_done")), job.get("ig_media_id") or "skip"))
    return job


def mark_published(rec, job, base=None, log=print):
    """يسجل النشر على السجل: المعاد، المعرّفات، ووقت النشر."""
    rec = dict(rec or {})
    job = job if isinstance(job, dict) else {}
    rec["published"] = {
        "at": _stamp(now_cairo()),
        "video_id": job.get("video_id") or "",
        "fb_video_id": job.get("fb_video_id") or "",
        "tiktok": bool(job.get("tiktok_done")),
        "ig_media_id": job.get("ig_media_id") or "",
    }
    write_record(rec, base=base, log=log)
    return rec


def mark_skipped(rec, reason, base=None, log=print):
    """يسجل إن الموعد ده اتخطى والسبب - عشان يبان في الريبو مش في اللوج بس."""
    rec = dict(rec or {})
    rec["skipped"] = {"at": _stamp(now_cairo()), "reason": str(reason)[:500]}
    write_record(rec, base=base, log=log)
    return rec


# ---------- git ----------

def stage_record(path, base=None, log=print):
    """يحط السجل في الـindex، و«Save state» بعديه بيعمل commit للكل مع بعض."""
    base = base or config.BASE
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    try:
        r = subprocess.run(["git", "add", "-f", path], cwd=base,
                           capture_output=True, text=True, timeout=60)
    except Exception as e:
        log("PREP: git add فشل (%r)" % (e,))
        return False
    if r.returncode != 0:
        log("PREP: git add فشل: %s" % ((r.stderr or "").strip()[:200],))
        return False
    return True


# ---------- CLI ----------

def _write_github_output(pairs, log=print):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            for key, value in pairs.items():
                f.write("%s=%s\n" % (key, str(value).replace("\n", " ")))
    except Exception as e:
        log("PREP: مش قدرت أكتب GITHUB_OUTPUT (%r)" % (e,))


def _record_cmd(args, log=print):
    base = args.base or config.BASE
    st = {}
    try:
        from autovideo import state as state_mod
        st = state_mod.load(os.path.join(base, "state.json"))
    except Exception as e:
        log("PREP: الحالة مقروش (%r)" % (e,))
    job = (st or {}).get("job") or {}
    video = args.video or os.path.join(base, "work", "final.mp4")
    # work/final.mp4 is tracked in the repository, so a failed build can leave
    # yesterday's file in place. Never mark that stale file ready for today's
    # publish slot: the workflow writes this marker only after a successful build.
    if os.environ.get("GITHUB_ACTIONS") == "true":
        try:
            from autovideo.publish import fresh
            if not fresh.is_fresh(video):
                log("PREP: الفيديو ليس من تشغيل التجهيز الحالي - السجل سيتقفل")
                video = os.path.join(base, ".autovideo-no-fresh-video.mp4")
        except Exception as e:
            log("PREP: فشل التحقق من علامة حداثة الفيديو (%r) - السجل سيتقفل" % (e,))
            video = os.path.join(base, ".autovideo-no-fresh-video.mp4")
    if job.get("fact_check_skipped"):
        retry_fact_check(job, log=log)
    rec = build_record(args.slot, args.publish_at, revision=args.revision,
                       run_id=args.run_id, job=job, video_path=video,
                       base=base, edit_note=args.edit_note, log=log)
    path = write_record(rec, base=base, log=log)
    stage_record(path, base=base, log=log)
    _write_github_output({"status": rec["status"],
                          "problems": " | ".join(rec.get("problems") or []),
                          "drive_link": rec.get("drive_link") or "",
                          "title": rec.get("title") or ""}, log=log)
    if rec["status"] == "ready":
        print("PREP READY: %s - %s" % (rec["slot"], str(rec.get("title"))[:70]),
              flush=True)
        if rec.get("drive_link"):
            print("PREP LINK: %s" % rec["drive_link"], flush=True)
        print("::notice::الفيديو جاهز للمعاد %s - %s"
              % (rec["publish_at"], str(rec.get("title"))[:120]), flush=True)
    elif _is_pending(rec["status"]):
        why = "; ".join(rec.get("problems") or [])
        print("PREP PENDING_CHECK: %s" % why[:600], flush=True)
        print("::warning::التجهيز اتبنى والنص لسه مااتدققش - الفحص بيتعاد تلقائي "
              "وقت النشر: %s" % why[:400], flush=True)
    else:
        why = "; ".join(rec.get("problems") or [])
        print("PREP FAILED: %s" % why[:600], flush=True)
        print("::error::التجهيز فشل - الموعد مش هينشر: %s" % why[:400], flush=True)
    return 0


def _gate_cmd(args, log=print):
    base = args.base or config.BASE
    # سجل pending_check: بنعيد الفحص هنا قبل ما البوابة تقرر، عشان الفيديو
    # اللي اتبنى كامل مايضيعش عشان الكوتة كانت خلصانة وقت التجهيز.
    rec0 = latest(args.slot, args.publish_at, base=base)
    if rec0 is not None:
        retry_check(rec0, base=base, log=log)
    # مسار فاضي = البوابة بتقرر من السجل، والملف بيتأكد بعد التنزيل. قبل كده
    # كانت البوابة ترفض دايمًا لأن --video مش بيتبعت ليها في مسار المواعيد.
    ok, reason, rec = gate(args.slot, args.publish_at, base=base,
                           video_path=(args.video or None))
    sha = state_sha_for_run((rec or {}).get("run_id"), base=base) if ok else ""
    if ok and not sha:
        ok, reason = False, "مش لاقي commit الحالة لتشغيل %s" % rec.get("run_id")
    _write_github_output({"ok": "1" if ok else "0",
                          "reason": reason,
                          "run_id": (rec or {}).get("run_id") or "",
                          "state_sha": sha,
                          "revision": (rec or {}).get("revision") or "",
                          "title": (rec or {}).get("title") or ""}, log=log)
    if ok:
        print("GATE OK: run %s rev %s - %s"
              % (rec.get("run_id"), rec.get("revision"),
                 str(rec.get("title"))[:70]), flush=True)
        print("GATE STATE SHA: %s" % sha, flush=True)
        return 0
    print("GATE SKIP: %s" % reason, flush=True)
    print("::error::الموعد %s مش هينشر: %s" % (args.publish_at, reason[:400]),
          flush=True)
    unpublished_report(base=base, log=log)
    if rec is not None:
        mark_skipped(rec, reason, base=base, log=log)
        stage_record(record_path(args.slot, args.publish_at, base), base=base, log=log)
    return 0


def _publish_cmd(args, log=print):
    base = args.base or config.BASE
    # الفحص ممكن يكون عدّى في خطوة البوابة: الحالة المسترجعة لسه فيها العلامة،
    # فبنشيلها هنا قبل النشر عشان بوابة البناء ما تقفلش على فيديو متدقق.
    rec0 = latest(args.slot, args.publish_at, base=base)
    if (rec0 or {}).get("check_retry"):
        clear_skip_flag(base=base, log=log)
    ok, reason, rec = gate(args.slot, args.publish_at, base=base,
                           video_path=args.video)
    if not ok:
        print("GATE SKIP: %s" % reason, flush=True)
        print("::error::مفيش نشر: %s" % reason[:400], flush=True)
        if rec is not None:
            mark_skipped(rec, reason, base=base, log=log)
            stage_record(record_path(args.slot, args.publish_at, base), base=base, log=log)
        return 1
    try:
        job = publish_prepared(rec, args.video, base=base, log=log)
    except Refused as e:
        print("PUBLISH REFUSED: %s" % str(e)[:500], flush=True)
        print("::error::النشر اترفض: %s" % str(e)[:400], flush=True)
        mark_skipped(rec, "رفض النشر: %s" % e, base=base, log=log)
        stage_record(record_path(args.slot, args.publish_at, base), base=base, log=log)
        return 1
    mark_published(rec, job, base=base, log=log)
    stage_record(record_path(args.slot, args.publish_at, base), base=base, log=log)
    return 0


def _restore_cmd(args, log=print):
    base = args.base or config.BASE
    try:
        job = restore_job(args.state_sha, base=base, log=log)
    except Refused as e:
        print("RESTORE REFUSED: %s" % str(e)[:400], flush=True)
        print("::error::مش قادر أرجّع حالة التجهيز: %s" % str(e)[:300], flush=True)
        return 1
    print("RESTORE OK: %s" % str(job.get("title"))[:70], flush=True)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m autovideo.prep")
    sub = p.add_subparsers(dest="cmd", required=True)

    rec = sub.add_parser("record", help="يسجل نتيجة تشغيل التجهيز")
    rec.add_argument("--slot", required=True)
    rec.add_argument("--publish-at", required=True)
    rec.add_argument("--revision", default="1")
    rec.add_argument("--run-id", default="")
    rec.add_argument("--edit-note", default="")
    rec.add_argument("--video", default="")
    rec.add_argument("--base", default="")
    rec.set_defaults(fn=_record_cmd)

    gat = sub.add_parser("gate", help="يقرر ينشر ولا لأ، ويطلع رقم التشغيل والـsha")
    gat.add_argument("--slot", required=True)
    gat.add_argument("--publish-at", required=True)
    gat.add_argument("--video", default="")
    gat.add_argument("--base", default="")
    gat.set_defaults(fn=_gate_cmd)

    pub = sub.add_parser("publish", help="ينشر الفيديو الجاهز")
    pub.add_argument("--slot", required=True)
    pub.add_argument("--publish-at", required=True)
    pub.add_argument("--video", required=True)
    pub.add_argument("--base", default="")
    pub.set_defaults(fn=_publish_cmd)

    res = sub.add_parser("restore", help="يرجّع job الفيديو من commit التجهيز")
    res.add_argument("--state-sha", required=True)
    res.add_argument("--base", default="")
    res.set_defaults(fn=_restore_cmd)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
