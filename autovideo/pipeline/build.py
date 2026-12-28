"""التشغيل الكامل: من state.json لحد الرفع وحفظ السجل.

الترتيب هو نفسه في النسخة القديمة بالظبط: صحة الجهاز، تنظيف معلّق،
مهمة جديدة، مطابقة الحالة مع الملفات، المراحل الثلاثة بالتوازي، فحص
الاكتمال، الدمج، الحفظ المحلي، الرفع منصة منصة، الغلاف، ثم السجل.
"""
import os
import subprocess
import sys
import threading
import time

from autovideo import config, errors, history, state, upload_log
from autovideo.errors import PermanentError, QuotaStop
from autovideo.media import audio as media_audio
from autovideo.media import images as media_images
from autovideo.media import providers as media_providers
from autovideo.media import text as media_text
from autovideo.media import video as media_video
from autovideo.notify import notify
from autovideo.pipeline import job as job_mod
from autovideo.pipeline import length, local, maintenance, pace, review, verify
from autovideo.pipeline import scenes
from autovideo.pipeline.deliver import ig_deliver
from autovideo.publish import facebook as facebook_publish
from autovideo.publish import fresh as fresh_mark
from autovideo.publish import drive as drive_upload
from autovideo.publish import orchestrator
from autovideo.script import factcheck
from autovideo.script import providers as text_providers
from autovideo.script import writer as writer_mod
from autovideo.publish.instagram import cleanup_pending as ig_cleanup_pending
from autovideo.publish.instagram import upload_instagram
from autovideo.uncertain import resolve_uncertain


def _reuse_missing_media(job, work, cfg):
    """مشهد من غير أي ميديا: نعيد استخدام ميديا مشهد تاني بقص مختلف.

    مزود الصور لما يقع (Pollinations 402 مثلاً) مشهد واحد بيوقف الفيديو كله.
    بدل كده بناخد مقطع مشهد قريب ونقصه قص مختلف، والبناء بيكمل. لو مفيش أي
    ميديا في الفيديو كله، بنسيب الفحص الصارم يوقف البناء زي الأول.
    """
    items = job.get("scenes") or []
    n = len(items)

    def _has(i):
        return (bool(items[i].get("clip"))
                and os.path.isfile(os.path.join(work, "%d.mp4" % i)))

    if not any(_has(i) for i in range(n)):
        return 0
    try:
        w, h = str(cfg.get("video_res") or "1920x1080").lower().split("x")
        w, h = int(w), int(h)
    except (TypeError, ValueError):
        w, h = 1920, 1080
    reused = 0
    for i in range(n):
        if _has(i):
            continue
        src = next((j for j in range(i - 1, -1, -1) if _has(j)), None)
        if src is None:
            src = next((j for j in range(i + 1, n) if _has(j)), None)
        if src is None:
            continue
        dst = os.path.join(work, "%d.mp4" % i)
        srcp = os.path.join(work, "%d.mp4" % src)
        vf = "crop=iw-160:ih-90:80:45,scale=%d:%d,setsar=1" % (w, h)
        # القص بيتغير، التعليق لأ: المقطع المعاد استخدامه بياخد صوت مشهده هو،
        # و-an بتفضل للحالة اللي الصوت فيها مش موجود أصلاً.
        mp3 = os.path.join(work, "%d.mp3" % i)
        if os.path.exists(mp3):
            # المقطع المانح ممكن يكون أقصر من صوت المشهد: التشغيل #108 خد ميديا
            # مشهد 9.64s لمشهد صوته 11.06s، و-shortest قص المقطع على طول
            # المانح، فوقف البناء عند فحص المقاطع قبل الدمج. -stream_loop
            # بيكرر المانح لحد ما الصوت يخلص، والطول بيقف على طول الصوت نفسه.
            d_audio = media_video.duration_or_zero(mp3)
            cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                   "-stream_loop", "-1", "-i", srcp,
                   "-i", mp3, "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k"]
            if d_audio > 0:
                cmd += ["-t", "%.3f" % d_audio]
            else:
                cmd += ["-shortest"]
            cmd.append(dst)
        else:
            cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", srcp,
                   "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-an", dst]
        try:
            subprocess.run(cmd, check=True, timeout=600,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except subprocess.CalledProcessError as e:
            err = e.stderr or b""
            err = err.decode("utf-8", "replace") if isinstance(err, bytes) else str(err)
            print("IMAGE scene %d: reuse failed (ffmpeg %s): %s"
                  % (i + 1, e.returncode, err.strip()[-200:]), flush=True)
            continue
        except Exception as e:
            print("IMAGE scene %d: reuse failed (%s)" % (i + 1, repr(e)[:200]),
                  flush=True)
            continue
        items[i]["clip"] = True
        reused += 1
        print("IMAGE scene %d: no provider, reusing scene %d media with a different crop"
              % (i + 1, src + 1), flush=True)
    return reused


STALE_JOB_HOURS = 6
MAX_JOB_ATTEMPTS = 3
STAGE_ENV = "AV_STAGE"

# عمال المراحل: الصور والصوت نداءات شبكة، فالتوازي هو اللي بيقصّر الوقت.
# الصور 6 (نفس السقف القديم، بس الافتراضي بقى 6) والصوت 6، والاتنين
# بيتظبطوا من config.json لو مزود وقع أو رمى 429.
IMAGE_WORKERS = 6
MAX_IMAGE_WORKERS = 6
AUDIO_WORKERS = 6
MAX_AUDIO_WORKERS = 6

# أعلام النشر عايشة في ملفين: الفيديو بيقرا custom_settings.json (upload_yt...)،
# والإذكار والاقتباسات بيقروا config.json (upload_youtube...). لو اتنين منهم
# اختلفوا، التشغيل بيطبع سطر يوضح كده بدل ما يفضل الفرق مخفي.
FLAG_PAIRS = (("upload_yt", "upload_youtube"),
              ("upload_facebook", "upload_facebook"),
              ("upload_tiktok", "upload_tiktok"),
              ("upload_instagram", "upload_instagram"))


def flag_drift(custom, cfg):
    """[(مفتاح الفيديو، قيمته، مفتاح config، قيمته)] للأعلام اللي اختلفت."""
    out = []
    for ckey, gkey in FLAG_PAIRS:
        if ckey in (custom or {}) and gkey in (cfg or {}):
            if bool(custom[ckey]) != bool(cfg[gkey]):
                out.append((ckey, bool(custom[ckey]), gkey, bool(cfg[gkey])))
    return out


def stage(cfg=None):
    """مرحلة البناء: "script" (السكربت وبس، للمراجعة) أو "full" (فيديو كامل).

    الافتراضي full عشان التشغيل اليومي التلقائي ما يتغيرش. المصدر: متغير
    البيئة AV_STAGE (اللي الوركفلو بيحطه من الـinput)، وإلا مفتاح stage في
    الإعدادات.
    """
    cfg = config.CFG if cfg is None else cfg
    v = str(os.environ.get(STAGE_ENV) or cfg.get("stage") or "full").strip().lower()
    if v == "script":
        return "script"
    # prep: الفيديو يتعمل ويتفحص ويتحفظ في الـartifact، ومفيش أي رفع. النشر
    # بيحصل في تشغيل تاني في المعاد (autovideo/prep.py).
    if v == "prep":
        return "prep"
    return "full"


# علامات معناها "مش عارفين نتيجة الرفع": المهمة اللي فيها واحدة منهم هي السجل
# الوحيد إن حاجة ممكن تكون اتنشرت خلاص، فممنوع تتمسح.
UNCONFIRMED_FLAGS = ("yt_upload_uncertain", "fb_upload_uncertain",
                     "tiktok_upload_uncertain", "ig_upload_uncertain",
                     "ig_publish_uncertain")


def unconfirmed_flags(job):
    """أسماء العلامات المفتوحة اللي معناها نتيجة رفع مش معروفة."""
    return [f for f in UNCONFIRMED_FLAGS if (job or {}).get(f)]


def _discard_stale_job(st, work):
    """يمسح مهمة غير مكتملة قديمة عشان ما تتعادش كل تشغيل بنفس الموضوع.

    من غير كده أي تشغيل فاشل بيسيب المهمة في state.json، والتشغيل اللي بعده
    بيكمّل نفس المهمة: نفس الموضوع ونفس السكربت ونفس الصور.

    استثناء واحد: مهمة فيها رفع نتيجته مش معروفة (unconfirmed) مابتتمسحش أبدًا،
    مهما قدمت أو كترت محاولاتها - هي السجل الوحيد إن حاجة ممكن تكون على القناة.
    """
    job = st.get("job")
    if not job or job.get("uploaded"):
        return False
    open_flags = unconfirmed_flags(job)
    if open_flags:
        print("Keeping unfinished job (not discarding): upload outcome unconfirmed "
              "(%s) - it is the only record that something may already be on the "
              "channel: %s" % (", ".join(open_flags), str(job.get("topic") or "")[:60]),
              flush=True)
        return False
    try:
        hours = float(config.CFG.get("job_max_hours", STALE_JOB_HOURS))
    except (TypeError, ValueError):
        hours = STALE_JOB_HOURS
    try:
        max_tries = int(config.CFG.get("job_max_attempts", MAX_JOB_ATTEMPTS))
    except (TypeError, ValueError):
        max_tries = MAX_JOB_ATTEMPTS
    started = float(job.get("started_at") or 0)
    age = ((time.time() - started) / 3600.0) if started else 0.0
    tries = int(job.get("attempts") or 0)
    if age < hours and tries < max_tries:
        return False
    print("Discarding unfinished job (%.1fh old, %d attempt(s)): %s"
          % (age, tries, str(job.get("topic") or "")[:60]), flush=True)
    for name in os.listdir(work):
        try:
            os.remove(os.path.join(work, name))
        except OSError:
            pass
    st["job"] = None
    _save(st)
    return True


class Hooks:
    """الأجزاء اللي لسه بتتبني (الصور المصغرة، الحفظ المحلي، تنظيف work).

    كل واحدة دالة عادية، فالمسار الرئيسي بيشتغل من غيرها ومن غير أي شرط خاص.
    """

    def __init__(self, health_check=None, wipe_work=None, save_local=None,
                 set_thumbnail=None, make_thumb_fb=None, image_providers=None,
                 thumb_bg=None):
        self.health_check = health_check or maintenance.health_check
        self.wipe_work = wipe_work or maintenance.wipe_work
        self.save_local = save_local or local.save_local
        self.set_thumbnail = set_thumbnail or set_youtube_thumbnail
        self.make_thumb_fb = make_thumb_fb or _fb_thumbnail
        self.image_providers = image_providers or {}
        self.thumb_bg = thumb_bg


def _save(st):
    state.save(st)


def _refresh_stale_clips(job, work):
    """مقطع أقدم من صوته أو أقصر منه = مقطع مش مطابق: لازم يتعاد.

    ده اللي كان بيخلي مشهد يتوسّع بعد ما اتعمل صوته، فيفضل مقطعه القديم
    (بصوت قديم أو من غير صوت) ويوصل للدمج كده.
    """
    fixed = 0
    for i, sc in enumerate(job.get("scenes") or []):
        if not sc.get("clip"):
            continue
        mp4 = os.path.join(work, "%d.mp4" % i)
        mp3 = os.path.join(work, "%d.mp3" % i)
        try:
            stale = (not os.path.exists(mp4) or not os.path.exists(mp3)
                     or os.path.getmtime(mp4) < os.path.getmtime(mp3))
            if not stale:
                d_clip = media_video.duration_or_zero(mp4)
                d_mp3 = media_video.duration_or_zero(mp3)
                stale = d_mp3 > 0 and d_clip + 0.05 < d_mp3
                if stale:
                    print("CLIP STALE: scene %d clip %.2fs < audio %.2fs - rebuilding"
                          % (i + 1, d_clip, d_mp3), flush=True)
            if stale:
                if os.path.exists(mp4) and os.path.exists(mp3) and \
                        os.path.getmtime(mp4) < os.path.getmtime(mp3):
                    print("CLIP STALE: scene %d clip is older than its audio - rebuilding"
                          % (i + 1), flush=True)
                sc["clip"] = False
                fixed += 1
        except Exception as e:
            print("CLIP STALE: scene %d could not be checked (%r) - rebuilding"
                  % (i + 1, e), flush=True)
            sc["clip"] = False
            fixed += 1
    return fixed


def _assert_clips(job, work):
    """قبل الدمج: كل مقطع فيه صوت وطوله يغطي صوت مشهده.

    الفحص ده كان بيحصل بعد الدمج (٢١٠ ثانية شغل) وبيرمي برسالة عن المشاهد
    الضايعة؛ هنا بيوقف قبل الدمج وباسم المشهد وسببه.
    """
    bad = []
    for i, sc in enumerate(job.get("scenes") or []):
        mp4 = os.path.join(work, "%d.mp4" % i)
        mp3 = os.path.join(work, "%d.mp3" % i)
        if not os.path.exists(mp4):
            bad.append("%d (مفيش مقطع)" % (i + 1))
            continue
        if not media_video.has_audio(mp4):
            bad.append("%d (المقطع من غير مسار صوت)" % (i + 1))
            continue
        d_clip = media_video.duration_or_zero(mp4)
        d_mp3 = media_video.duration_or_zero(mp3)
        if d_mp3 > 0 and d_clip + 0.05 < d_mp3:
            bad.append("%d (المقطع %.2fs أقصر من صوته %.2fs)" % (i + 1, d_clip, d_mp3))
    if bad:
        raise PermanentError("مقاطع مش سليمة قبل الدمج - البناء وقف بدل ما يعمل فيديو "
                             "من غير تعليق: " + "، ".join(bad))


def mixed_voice_scenes(job):
    """أرقام المشاهد اللي اتنطقت بصوت بديل (1-based)."""
    return [i + 1 for i, sc in enumerate(job.get("scenes") or [])
            if sc.get("voice_fallback")]


def note_cut_length(job, custom=None, cfg=None, kept=0, had=0):
    """كام ثانية الكلام اللي القص رماه، وهل الفيديو بقى أقصر من المطلوب.

    تشغيل 69: السكربت اتكتب لهدف 210 ثانية على 21 مشهد، وبعدين القص ساب 10
    مشاهد، والفيديو طلع 120 ثانية. اللوج ماكانش بيقول غير "keeping the first
    10" - وده بالظبط اللي خلّى تشغيل قصير يعدّي على إنه SUCCESS.
    """
    # القص نفسه بيتسجل على المهمة: مرحلة الطول بتستخدمه بعدين عشان
    # تعرف إن الهدف جاي من عدد المشاهد مش من السكربت (تشغيل 131).
    job["scene_cap"] = {"kept": kept, "had": had}
    try:
        texts = [str(sc.get("narration") or sc.get("tts") or "")
                 for sc in job.get("scenes") or []]
        speech = pace.text_secs(texts, cfg)
    except Exception:
        return
    try:
        requested = float(job.get("requested_secs")
                          or float(job_mod.minutes(custom, cfg) or 0) * 60.0)
    except (TypeError, ValueError):
        requested = 0.0
    if requested <= 0:
        print("QUICK MODE: %d scenes left, about %.0fs of narration" % (kept, speech),
              flush=True)
        return
    share = speech / requested
    print("QUICK MODE: the %d scenes left carry about %.0fs of narration against the "
          "%.0fs target (%.0f%%)" % (kept, speech, requested, share * 100), flush=True)
    if share < 0.8:
        print("LENGTH: SHORT VIDEO - the scene cap keeps %.0fs of a %.0fs target "
              "(%.0f%%): the rest of the script is thrown away before any media is "
              "made, so this run cannot fill the length it was configured for"
              % (speech, requested, share * 100), flush=True)
        job["short_video"] = {"secs": round(speech, 1), "target": round(requested, 1),
                              "share": round(share, 3),
                              "cause": "scene cap %d of %d" % (kept, had)}


def capped_target(job, work=None, cfg=None, target=0.0):
    """هدف الطول في الوضع السريع: من اللي المشاهد الباقية بتنطقه فعلًا.

    في الوضع السريع (scenes=N) الطلب الأصلي محسوب من عدد المشاهد
    (N × 0.35 دقيقة) مش من السكربت. لو المشاهد الباقية أطول من الرقم
    ده، الفيديو بيطلع أطول من هدف مش من السكربت أصلًا، وبوابة الطول
    كانت بتوقف البناء على رقم ثابت (تشغيل 131: 111 ثانية مقابل 84).
    هنا الهدف بيتحسب من الصوت اللي اتقاس فعلًا لنفس المشاهد - نفس
    حساب هدف التحقق النهائي، مش رقم ثابت لكل مشهد.
    """
    cfg = config.CFG if cfg is None else cfg
    if not (job or {}).get("scene_cap"):
        return target
    try:
        rebuilt = length.measured_target(job, work, 0.0, cfg)
    except Exception as e:
        print("QUICK MODE: target rebuild skipped: %r" % (e,), flush=True)
        return target
    if not rebuilt or rebuilt <= 0:
        return target
    if abs(float(rebuilt) - float(target)) <= 1.0:
        return target
    cap = job.get("scene_cap") or {}
    print("QUICK MODE: target rebuilt from the kept scenes: %.0fs instead of "
          "the %.0fs from the scene cap (%s of %s scenes)"
          % (rebuilt, target, cap.get("kept"), cap.get("had")), flush=True)
    job["requested_secs"] = round(float(rebuilt), 1)
    job["target_secs"] = round(float(rebuilt), 1)
    return float(rebuilt)


def should_record_pace(job):
    """هل نتعلم سرعة الصوت من التشغيل ده؟ لأ لو الفيديو بصوتين: السرعة خليط."""
    return bool(job.get("measured_wpm")) and not mixed_voice_scenes(job)


def _finish(st, rc):
    """نهاية تشغيل: نقفل العلامة قبل أي return، عشان الجدولة تعرف إنه خلص."""
    job = (st or {}).get("job")
    if isinstance(job, dict):
        # النتيجة بتتسجل على المهمة كمان: مهمة خلصت بشكل طبيعي (نجاح أو فشل)
        # مابتقفلش التشغيل اللي بعده، عكس الرفع المش متأكد منه.
        job["last_result"] = str(rc)
    state.end_run(st)
    try:
        state.save(st)
    except Exception as e:
        print("state save failed at the end: %r" % (e,), flush=True)
    return rc


def close_run_after_failure(why=""):
    """تشغيل فشل بشكل مرئي: نقفل علامة التشغيل عشان الجدولة ماتتقفلش للأبد.

    الفرق بين الفشل ده وبين قتل العملية: القتل بيسيب العلامة مفتوحة (احتمال
    نشر مكرر)، فالتشغيل المجدول اللي بعده بيترفض. أما الفشل اللي شفناه
    وطبعناه فبنعرف إن العملية وقفت قبل الرفع أو مع أعلام رفع مش متأكد، فبنقفل
    العلامة والمهمة تفضل مفتوحة عشان التشغيل الجاي يكمّلها.
    """
    try:
        if not os.path.exists(state.STATE_FILE):
            return
        st = state.load()
    except Exception as e:
        print("Run marker not closed: %r" % (e,), flush=True)
        return
    run = st.get("run")
    if not isinstance(run, dict) or run.get("finished"):
        return
    job = st.get("job")
    if isinstance(job, dict):
        job["last_result"] = "FAILED"
    run["finished"] = True
    run["ended"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        state.save(st)
    except Exception as e:
        print("state save failed after failure: %r" % (e,), flush=True)
        return
    print("Run marker closed after failure (%s): the job stays open and a "
          "scheduled run resumes it instead of being blocked" % (why or "error"),
          flush=True)


def set_youtube_thumbnail(job, video_id):
    """يرسم الغلاف ويرفعه ليوتيوب. بيرجع True/False."""
    from autovideo.media.thumbnails import make_thumb
    from autovideo.publish.youtube import set_thumbnail as upload_thumb
    return upload_thumb(job, video_id, make_thumb)


def _fb_thumbnail(job):
    """غلاف فيسبوك (1200x630) أو None."""
    from autovideo.media.thumbnails import make_thumb_fb
    return make_thumb_fb(job)


def main(hooks=None, cfg=None, st=None, gemini_fn=None, do_upload=True):
    """تشغيل واحد كامل. بيرجع "SUCCESS" أو "INCOMPLETE"، وبيرمي لو المهمة اتوقفت."""
    hooks = hooks or Hooks()
    cfg = config.CFG if cfg is None else cfg
    # حزام أمان على مستوى السلوت: نفس الموعد ماينشرش مرتين. المفتاح بيتحسب
    # مرة واحدة هنا لأن البناء بياخد وقت، ولو اتحسب في الآخر كان ممكن يقع في
    # سلوت تاني والسجل مايمنعش التكرار.
    slot_key = history.slot_key("video") if do_upload else None
    if slot_key and history.published_today(slot_key):
        print("already published today, skipped (%s)" % slot_key, flush=True)
        return "SUCCESS"
    # تشغيل جديد: الكوتة مش معروفة إنها خلصت لحد ما نداء يقول كده
    errors.reset_quota()
    # ميزانية OpenRouter المجانية قبل أي شغل: عشان أي تدهور بعد كده يبقى مفهوم
    text_providers.log_budget(log=print, cfg=cfg, where="build start")
    # تقدير الطول: موديل النص، والسرعة المقاسة بتتطبع للمقارنة
    pace.apply(cfg)
    config.ensure_work()
    work = config.WORK

    st = state.load() if st is None else st
    rid = state.run_id()
    # تشغيل مجدول على حالة نصها ناقص = خطر نشر مكرر. بنرفض قبل أي شغل.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        why = state.mid_job_reason(st, rid)
        if why:
            raise PermanentError("تشغيل مجدول اترفض: " + why)
    # تشغيل مجدول مش بينتظر مراجعة سكربت: المهمة اللي وقفت عند stage=script
    # بتتمسح في التشغيل المجدول عشان الجدولة ماتقفش، والتشغيل اليدوي بيكمّلها.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        pending = st.get("job") or {}
        if pending.get("script_only") and not state.has_uncertain_upload(pending):
            print("Scheduled run: discarding a script-only job (%s)"
                  % str(pending.get("topic") or "")[:60], flush=True)
            st["job"] = None
    state.begin_run(st, rid)
    try:
        _save(st)
    except Exception:
        pass
    _discard_stale_job(st, work)
    # إعدادات اللوحة بتتقري مرة واحدة هنا، وبتوصل للمهمة الجديدة وللسياسة مع بعض.
    custom = config.custom()
    for ckey, cval, gkey, gval in flag_drift(custom, cfg):
        print("FLAGS differ: custom_settings.%s=%s vs config.json.%s=%s "
              "(the video run uses the first, adhkar/quotes the second)"
              % (ckey, cval, gkey, gval), flush=True)
    t0 = scenes.stage("health")
    hooks.health_check()
    scenes.stage_end("health", t0)

    current = st.get("job")
    if current and current.get("drive_cleanup_pending"):
        ig_cleanup_pending(current, st, cfg, save_callback=_save)

    # غلاف أو سجل متأخر لمهمة مكتملة: يتعالج من غير إعادة رفع الفيديو
    if current and current.get("uploaded") and current.get("thumb_pending") and current.get("video_id"):
        current["thumb_done"] = bool(hooks.set_thumbnail(current, current["video_id"]))
        current["thumb_pending"] = not current["thumb_done"]
        _save(st)
    if current and current.get("uploaded") and current.get("history_pending"):
        if current.get("hist_id") is None:
            current["hist_id"] = int(time.time() * 1000)
        _save(st)
        if not history.add(current):
            raise PermanentError("History لم يُحفظ؛ تم الاحتفاظ بالمهمة ومنع إنشاء مهمة جديدة")

    if not st.get("job") or (st["job"].get("uploaded") and not st["job"].get("history_pending")):
        t0 = scenes.stage("new_job")
        job_mod.new_job(
            st, _save, custom=custom, gemini_fn=gemini_fn,
            wipe_fn=hooks.wipe_work, thumb_bg_fn=hooks.thumb_bg,
            tashkeel_fn=lambda data: media_text.add_tashkeel(
                data, gemini_fn or writer_mod.gemini, cfg=cfg))
        scenes.stage_end("new_job", t0)
        # بعد مرحلة السكربت: كام طلب مجاني اتحرق فعلاً في الكتابة
        text_providers.log_budget(log=print, cfg=cfg,
                                  where="after the script phase")

    job = st["job"]

    # بوابة بشرية: اقتباسات شرعية كتير بلا مصدر في نفس الجملة = وقفة للمراجعة.
    # الموافقة بتتسجل في المهمة نفسها (state.json) وبتتكتب بس لما حد يشغّل
    # بالعلم AV_APPROVE_UNSOURCED=1؛ التشغيل المجدول مابيحطهوش أبدًا.
    if os.environ.get("AV_APPROVE_UNSOURCED") == "1" and not job.get("script_gate_approved"):
        job["script_gate_approved"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                       "by": "AV_APPROVE_UNSOURCED"}
        _save(st)
    if script_gate(job, cfg, st, _save):
        return "SCRIPT"
    # بوابة الموضوع: موضوع مالوش مقال ويكيبيديا مطابق بيتوقف قبل أي رندر،
    # ومابنعيدهاش على مهمة نصها مبني بالفعل (استكمال تشغيل).
    if not any(sc.get("image") or sc.get("audio") or sc.get("clip")
               for sc in job.get("scenes") or []):
        factcheck.topic_guard(job.get("topic", ""), cfg=cfg)
    # وضع سريع: أول N مشاهد بس. الوضع التلقائي بيحسب عدد المشاهد من الدقايق
    # (scenes_for) وبيتجاهل custom_settings.scenes، فبنقص هنا بعد ما المهمة
    # اتعملت وقبل أي صورة أو صوت. الشرط إن المشاهد لسه فاضية عشان ما نقصّش
    # مهمة نصها مبني.
    try:
        want = int((custom or {}).get("scenes") or 0)
    except (TypeError, ValueError):
        want = 0
    if want > 0 and len(job.get("scenes") or []) > want:
        empty = not any(sc.get("image") or sc.get("audio") or sc.get("clip")
                        for sc in job["scenes"])
        if empty:
            had = len(job["scenes"])
            job["scenes"] = job["scenes"][:want]
            for key in ("scene_starts", "chapters"):
                if isinstance(job.get(key), list) and len(job[key]) > want:
                    job[key] = job[key][:want]
            print("QUICK MODE: keeping the first %d of %d scenes" % (want, had), flush=True)
            note_cut_length(job, custom, cfg, want, had)
            _save(st)
        else:
            print("QUICK MODE: job already has media, keeping its %d scenes"
                  % len(job["scenes"]), flush=True)
    job["attempts"] = int(job.get("attempts") or 0) + 1
    job.setdefault("started_at", time.time())
    _save(st)

    # مرحلة السكربت: نوقف هنا قبل أي شغل صور أو صوت، بعد ما السكربت اتكتب
    # واتحفظ في state.json. التشغيل اللي بعده بـstage=full بيكمّل نفس المهمة.
    if stage(cfg) == "script":
        t0 = scenes.stage("script review")
        print(review.review_text(job), flush=True)
        try:
            path = review.write(job)
            print("Script saved for review: %s" % path, flush=True)
        except Exception as e:
            print("Could not write the review file:", repr(e)[:150], flush=True)
        scenes.stage_end("script review", t0)
        print("RESULT: SCRIPT ONLY (stage=script) - the job is kept in state.json; "
              "run again with stage=full to build the video", flush=True)
        job["script_only"] = True
        _finish(st, "SCRIPT_ONLY")
        return "SCRIPT"
    final = os.path.join(work, "final.mp4")

    # مطابقة الحالة مع الملفات قبل أي مرحلة، وبس لما الفيديو النهائي لسه ما اتعملش
    if not (job.get("final") and os.path.isfile(final)):
        try:
            fixed = state.reconcile(job, work, final)
            if fixed:
                print("state fixed before build: %d" % fixed)
                _save(st)
        except Exception as e:
            print("state reconcile skipped:", repr(e)[:120])

    required = job_mod.delivery_policy(job, custom)
    _save(st)
    print("Topic:", job.get("topic", ""))

    if not job.get("notified_start"):
        notify("بدأ العمل", "الموضوع: " + str(job.get("topic", "")))
        job["notified_start"] = True
        _save(st)

    style = job.get("style")
    # سجل مصادر الوسائط ثابت على المهمة؛ أي صورة AI جديدة تدخل pending
    # بحالة review_required لحد ما الحقوق تتراجع، ومش بنسجل البرومبت نفسه.
    from autovideo import media_licenses
    ledger_id = str(job.get("media_ledger_id") or "").strip()
    if not ledger_id:
        ledger_id = media_licenses.new_video_id()
        job["media_ledger_id"] = ledger_id
        _save(st)

    def _record_media_asset(asset):
        media_licenses.record_asset(ledger_id, asset)

    # مزودو الميديا: لو محدش وصّلهم، بنبني الافتراضيين (Cloudflare + بديل AI).
    if not hooks.image_providers:
        hooks.image_providers = media_providers.build(
            cfg=cfg, work=work, scenes=job["scenes"], style=style,
            topic_en=job.get("topic_en", ""), topic=job.get("topic", ""),
            used_stock=job.setdefault("used_stock", []),
            asset_callback=_record_media_asset)
    providers = hooks.image_providers
    # حافظ على أي callback اختباري/مخصص، وسجّل كل أصل في سجل المهمة أيضًا.
    previous_asset_callback = providers.get("asset_callback")
    if previous_asset_callback is not _record_media_asset:
        def _combined_asset_callback(asset):
            if callable(previous_asset_callback):
                previous_asset_callback(asset)
            _record_media_asset(asset)
        providers["asset_callback"] = _combined_asset_callback
    # مزود الصور بيرمي 429 على الطلبات المتوازية كتير، فالسقف 6 وبيتظبط من
    # config.json (image_workers) لو احتاجنا ننزّله.
    try:
        img_workers = int(cfg.get("image_workers", IMAGE_WORKERS) or IMAGE_WORKERS)
    except (TypeError, ValueError):
        img_workers = IMAGE_WORKERS
    img_workers = max(1, min(MAX_IMAGE_WORKERS, img_workers))
    try:
        audio_workers = int(cfg.get("audio_workers", AUDIO_WORKERS) or AUDIO_WORKERS)
    except (TypeError, ValueError):
        audio_workers = AUDIO_WORKERS
    audio_workers = max(1, min(MAX_AUDIO_WORKERS, audio_workers))

    def _audio(i):
        return media_audio.make_audio(i, job["scenes"][i], work, cfg=cfg)

    # الصور والصوت مالهمش علاقة ببعض: كل مشهد بيكتب ملفه هو (i.jpg / i.mp3)
    # وكل مرحلة بتعلّم علمها هي، فترتيب المشاهد في الفيديو زي ما هو بالظبط.
    # بنشغل الصوت في خيط ورا بعضه مع الصور بدل ما نستنى الصور تخلص.
    audio_box = {}

    def _audio_phase():
        try:
            audio_box["done"] = scenes.parallel_phase(
                job, "audio", _audio, audio_workers, st, _save)
        except Exception as e:
            audio_box["error"] = e

    audio_thread = threading.Thread(target=_audio_phase, name="audio-phase", daemon=True)
    audio_thread.start()
    # طابور Pollinations: المشاهد المتوازية بتستنى دورها بدل ما تاخد
    # 402 كلها في نفس اللحظة (تشغيل 131). النداء المفرد مابيستناش.
    media_images.poll_queue(True)
    try:
        scenes.parallel_phase(
            job, "image",
            lambda i: media_images.make_image(i, job["scenes"][i], work, cfg, style, providers),
            img_workers, st, _save)
    finally:
        media_images.poll_queue(False)
        audio_thread.join()
    if audio_box.get("error") is not None:
        print(("Parallel phase audio failed: %r" % (audio_box["error"],))[:150], flush=True)

    # فرض الطول: نقيس الصوت الفعلي، وبنوسّع المشاهد القصيرة لحد
    # length_expand_passes محاولات، وبعد كل محاولة بنعيد صوت اللي اتغيّر بس
    # عشان القياس اللي بعدها يبقى على الصوت الجديد.
    t0 = scenes.stage("length")
    grew = False
    target = 0.0
    try:
        # هدف المهمة محسوب من النص بعد التدقيق، مش من الدقايق المطلوبة بس
        target = float(job.get("target_secs")
                       or float(job_mod.minutes(custom, cfg) or 0) * 60.0)
        target = capped_target(job, work, cfg, target)
        grew = length.enforce(
            job, work, target, cfg, gemini_fn=gemini_fn,
            audio_fn=lambda: scenes.parallel_phase(job, "audio", _audio, 3, st, _save))
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        print("Length enforcement skipped:", repr(e)[:150], flush=True)
    scenes.stage_end("length", t0)
    if grew:
        _save(st)

    # هدف التحقق النهائي بيتبنى من الصوت اللي اتقاس فعلًا + هوامش المقدمة
    # والخاتمة، مش من كلمات ÷ ثابت: الهدف المقدّر كان بيوقّع الفيديو على طول
    # قصير حتى لما كل كلام السكربت يكون اتنطق فعلًا.
    try:
        requested = float(job.get("requested_secs") or target or 0)
        measured = length.measured_target(job, work, requested, cfg)
        if should_record_pace(job):
            # بنسجّل إحصاء النص والثواني مع السرعة: المعاملات بتتعلم من التشغيلات دي
            pace.record(job["measured_wpm"], cfg=cfg,
                        texts=[str(sc.get("tts") or sc.get("narration") or "")
                               for sc in job.get("scenes") or []],
                        secs=length.audio_total(job, work))
        residual = abs(measured - float(job.get("target_secs") or 0)) if measured else 0.0
        if measured and residual > verify.RESIDUAL_FAIL_SECS:
            # التارجت مش مثبت: مانعيد ضبطه على القياس ده، والفحص نفسه هيفشل
            print("PACE: target stays unproven (residual %.1fs > %.1fs) - not "
                  "re-anchoring" % (residual, verify.RESIDUAL_FAIL_SECS), flush=True)
        elif measured and measured > 0 and abs(measured - float(job.get("target_secs") or 0)) > 0.5:
            job["target_secs"] = measured
            _save(st)
    except Exception as e:
        print("Measured target skipped:", repr(e)[:120], flush=True)

    # بوابة القِصر: تعليق أقل من length_accept_share من الهدف = فشل صريح
    try:
        length.check_accept(job, work, float(job.get("target_secs") or target or 0), cfg)
    except PermanentError:
        _save(st)
        raise

    # مقاطع قديمة بعد إعادة توليد الصوت كانت بتوصل للدمج من غير تعليق
    if _refresh_stale_clips(job, work):
        _save(st)
    scenes.parallel_phase(
        job, "clip",
        lambda i: media_video.make_clip(i, work, cfg,
                                        fallback_fn=providers.get("ai_shots_fallback")),
        2, st, _save)
    print("All scenes processed")

    # آخر حل للميديا: مشهد من غير صورة ولا مقطع بياخد ميديا مشهد تاني بقص مختلف،
    # عشان مزود صور واقع مايوقفش الفيديو كله. البناء بيقف بس لو مفيش ميديا خالص.
    if _reuse_missing_media(job, work, cfg):
        _save(st)

    # الفحص الصارم: كل مشهد لازم يكون له صورة وصوت ومقطع قبل الدمج
    missing = scenes.missing_scenes(job, work)
    if missing:
        causes = [v for v in (job.get("phase_errors") or {}).values() if v]
        extra = (" - " + "; ".join(causes)) if causes else ""
        print("scenes incomplete before concat: %s%s" % (",".join(missing), extra),
              flush=True)
        raise RuntimeError("scenes incomplete: " + ",".join(missing) + extra)

    if not job.get("final") or not os.path.isfile(final):
        _assert_clips(job, work)
        t0 = scenes.stage("concat")
        media_video.concat(job, work, cfg, image_fn=providers.get("image"))
        media_video.check_video(final, job, work)
        # الفحص اللي بيقرا الفيديو نفسه: المدة، الصوت، الترجمة المحروقة، العلامة
        verify.verify_final(final, job, work, cfg)
        job["final"] = True
        _save(st)
        scenes.stage_end("concat", t0)
        # علامة التشغيل: work/final.mp4 متسجل في الريبو، فمن غير العلامة دي
        # تشغيل بيفشل قبل الرندر بيسيب فيديو تشغيل قديم في work/ ويتنشر على
        # TikTok كإنه ناتج النهارده. tiktok_ci.post() بيفحص العلامة قبل الرفع.
        try:
            fresh_mark.mark(final)
        except Exception as e:
            print("FRESH: مش قادر أكتب علامة التشغيل:", repr(e)[:120], flush=True)

    # أعد محاولة إغلاق سجل الحقوق حتى لو كان الفيديو النهائي موجودًا من تشغيل سابق.
    # هذا يغطي فشل الكتابة المؤقت بعد نجاح QA؛ ولا يحوّل أي أصل review_required إلى verified.
    if job.get("final") and os.path.isfile(final):
        try:
            media_licenses.finalize_video(ledger_id, {
                "title": str(job.get("title") or job.get("topic") or "")[:200],
                "topic": str(job.get("topic") or "")[:200],
                "final_file": "final.mp4",
            })
        except Exception as e:
            print("MEDIA LICENSES: finalization pending:", repr(e)[:160], flush=True)
        else:
            _save(st)

    # مقاطع قصيرة (ريلز/شورتس/تيك توك) من الفيديو النهائي: بتتعمل بعد الفحص
    # وقبل أي رفع، وبتنسجّل في job["clips"]. المرحلة دي مابتعرفش المنصات -
    # النشر هو اللي بيقرر؛ وفشلها مايوقفش البناء لأن الفيديو نفسه سليم.
    if cfg.get("clips_enabled", True) and not job.get("clips_done"):
        t0 = scenes.stage("clips")
        try:
            from autovideo.clips import build as clips_build
            clips_build(job, work, final, cfg)
        except Exception as e:
            # السطر ده هو المكان الوحيد اللي بيقول إن المرحلة اتخطت، فلازم
            # يقول السبب كامل: النوع + الرسالة + هل الفيديو النهائي موجود.
            print("CLIPS: stage skipped - %s: %s (final exists=%s size=%s)"
                  % (type(e).__name__, str(e)[:300], os.path.exists(final),
                     (os.path.getsize(final) if os.path.exists(final) else 0)),
                  flush=True)
        _save(st)
        scenes.stage_end("clips", t0)

    # نسخة على Google Drive تتفرج عليها من الموبايل: بس لو الطلب قال
    # upload_drive، وبتتسجل في الحالة عشان ما تترفعش مرتين.
    if cfg.get("upload_drive") and not job.get("drive_file"):
        try:
            link = drive_upload.upload_final(final, cfg)
            job["drive_file"] = link
            job.pop("drive_error", None)
            _save(st)
            print("DRIVE: %s" % link, flush=True)
        except Exception as e:
            # السبب بيتسجل في الحالة كمان، مش في اللوج بس: سجل التجهيز بيقراه
            # ويكتبه في drive_error، عشان السجل مايقولش failed من غير تفسير.
            job["drive_error"] = (str(e) or repr(e))[:300]
            _save(st)
            print("DRIVE upload failed: %r" % (e,), flush=True)

    # الحفظ المحلي مستقل عن الرفع، ومابيتسجلش نجاحه غير بعد النسخ الفعلي
    if job.get("save_local_required") and not job.get("saved_file"):
        job["saved_file"] = hooks.save_local(final, "video")
        _save(st)

    # غلاف فيسبوك بيوصل من هنا مرة واحدة، عشان رفع فيسبوك يلاقيه.
    facebook_publish.DEFAULT_THUMB_FN = hooks.make_thumb_fb

    # مرحلة التجهيز: الفيديو اتعمل واتفحص واتحفظ (درايف لو مطلوب)، وبنقف هنا
    # قبل أي رفع. الـworkflow بيسجل سجل التجهيز من state.json، والنشر في المعاد
    # بياخد الـartifact ويكمّل. مابنوصلش لـhistory.add هنا: الفيديو ده لسه
    # ماتنشرش، وتسجيله كإنه اتنشر بيمنع السلوت الحقيقي إنه ينشر.
    if stage(cfg) == "prep":
        print("RESULT: PREP READY - the video is built and checked; nothing uploaded",
              flush=True)
        return _finish(st, "PREP_READY")

    if cfg.get("hold_before_upload"):
        print("HOLD: stopping before upload for manual review")
        raise PermanentError("hold_before_upload")

    mixed = mixed_voice_scenes(job)
    if mixed:
        # فيديو بصوتين مش مقبول على القناة: بيتعمل وبيتبلّغ، ومابينشرش لوحده
        print("SUMMARY: MIXED VOICE - scenes %s narrated with the fallback voice"
              % ", ".join(str(i) for i in mixed), flush=True)
        if do_upload:
            raise PermanentError(
                "فيديو بصوتين: المشاهد %s اتنطقت بصوت بديل، ومش هينشر من غير تدخل - "
                "شوف اللوج (MIXED VOICE) وقرر" % ", ".join(str(i) for i in mixed))

    # نص ما اتفحصش مش بينشر. لو فحص الحقائق ما جابش رد صالح، الفيديو بيتعمل
    # ويفضل على الجهاز، ومابيروحش لأي منصة - والسطر ده هو اللي بيقول كده في
    # اللوج. قبل كده كان البناء بيكمل وينشر نص مش متحقق منه.
    do_upload, unchecked = publish_gate(job, do_upload)

    if do_upload:
        job["kind"] = slot_key or job.get("kind") or history.slot_key("video")
        _upload_all(job, required, final, st, cfg, hooks)
    else:
        print("Uploads skipped (do_upload=False)")

    local_ok = (not job.get("save_local_required") or bool(job.get("saved_file")))
    # منصة مقفولة بالإعداد مش نقص في النشر، ولا تخلي التشغيل أحمر.
    skip_disabled(required)
    # الفيديو اللي اتوقف نشره عن قصد (فحص ناقص) مش «رفع ناقص»: البناء خلص،
    # والمنصات مش مطلوبة منه أصلاً.
    platforms_ok = True if unchecked else state.platform_complete(job, required)
    uncertain = state.has_uncertain_upload(job)

    if not local_ok or not platforms_ok or uncertain:
        job["uploaded"] = False
        job["history_pending"] = False
        _save(st)
        print("RESULT: INCOMPLETE", "local_ok=", local_ok,
              "platforms_ok=", platforms_ok, "uncertain=", uncertain)
        notify("المهمة غير مكتملة",
               "⏸ لم يتم تكرار أي منصة ناجحة. "
               "راجع حالات الرفع غير المؤكدة قبل إعادة المحاولة.")
        return _finish(st, "INCOMPLETE")

    job["hist_id"] = job.get("hist_id") or int(time.time() * 1000)
    job["uploaded"] = True
    job["history_pending"] = True
    _save(st)
    if not history.add(job):
        _save(st)
        raise PermanentError("فشل حفظ History؛ المهمة محفوظة ولن يبدأ فيديو جديد")
    _save(st)

    # work مايتنضفش غير بعد اكتمال التسليم والسجل
    try:
        hooks.wipe_work()
    except Exception as e:
        print("Work cleanup deferred:", repr(e)[:120])

    short = job.get("short_video") or {}
    print("RESULT: SUCCESS",
          "yt=" + str(job.get("video_id") or "skip"),
          "fb=" + str(job.get("fb_video_id") or "skip"),
          "tt=" + str(bool(job.get("tiktok_done"))),
          "ig=" + str(job.get("ig_media_id") or "skip"),
          *(["short=%.0fs/%.0fs" % (float(short["secs"]), float(short["target"]))]
            if short else []),
          *(["unchecked=1"] if job.get("fact_check_skipped") else []))
    if job.get("video_id"):
        notify("تم النشر",
               "✅ اكتملت المنصات المطلوبة\n" + str(job.get("title", ""))
               + "\nhttps://youtu.be/" + str(job.get("video_id")))
    else:
        notify("تمت المهمة",
               "✅ اكتملت المهمة المطلوبة\n" + str(job.get("title", "")))
    return _finish(st, "SUCCESS")


def publish_gate(job, do_upload):
    """(ننشر؟، اتوقفنا عشان الفحص ناقص؟).

    نص ما اتفحصش مش بينشر: لو فحص الحقائق ما جابش رد صالح، الفيديو بيتعمل
    ويفضل على الجهاز، ومابيروحش لأي منصة. قبل كده كان البناء بيكمل وينشر
    نص مش متحقق منه، والفحص الناقص كان مجرد سطر في اللوج.
    """
    skipped = (job or {}).get("fact_check_skipped")
    if not skipped:
        return do_upload, False
    print("PUBLISH BLOCKED: fact-check was skipped (%s) - the video is built but "
          "not uploaded anywhere" % str(skipped)[:160], flush=True)
    return False, True


UPLOAD_ERRORS_FILE = "upload_errors.jsonl"


def _log_upload_error(platform, job, exc):
    """يسجل فشل الرفع بالـtraceback في ملف الريبو وفي ملخص الرن.

    لوج جيت هاب مش بيتقري دايمًا، وفشل زي AttributeError من غير سطر الكود
    بيبقى تخمين. السطر هنا بيفضل في الريبو، ويبان في ملخص التشغيل.
    """
    import json as _json
    import os as _os
    import time as _time
    import traceback as _tb
    rec = {"at": _time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "platform": platform,
           "title": str((job or {}).get("title") or "")[:120],
           "error": repr(exc)[:300],
           "traceback": _tb.format_exc()[-4000:]}
    try:
        with open(UPLOAD_ERRORS_FILE, "a", encoding="utf-8") as f:
            f.write(_json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print("upload_errors.jsonl write failed:", repr(e)[:120])
    lines = [x for x in rec["traceback"].strip().splitlines() if x.strip()]
    print("::error::upload failed on %s: %s" % (platform, lines[-1][:200]), flush=True)
    path = _os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n### فشل رفع %s\n\n```\n%s\n```\n"
                        % (platform, rec["traceback"][-2500:]))
        except Exception:
            pass
    return rec


def _upload_all(job, required, final, st, cfg, hooks):
    """الرفع منصة منصة. فشل واحدة مايوقفش الباقي، والغلاف بعد يوتيوب."""
    # مفتاح السلوت بيتحط هنا مش وقت إنشاء المهمة: السجل مايتحسبش "سلوت
    # النهاردة" غير لما المهمة توصل لمرحلة النشر فعلاً.
    job["kind"] = job.get("kind") or history.slot_key("video")
    try:
        resolve_uncertain(job, st, _save,
                          {"yt": lambda: _find_uploaded(job)})
    except Exception as e:
        print("resolve_uncertain skipped:", repr(e)[:120])

    if required.get("yt") and not job.get("video_id"):
        if job.get("yt_upload_uncertain"):
            print("YouTube upload remains uncertain; automatic retry blocked")
        else:
            t0 = scenes.stage("youtube upload")
            try:
                orchestrator.upload_one("youtube", job, final, st, _save)
            except (QuotaStop, PermanentError):
                raise
            except Exception as e:
                _log_upload_error("youtube", job, e)
                print("YouTube upload failed, continuing:", repr(e)[:150])
            _save(st)
            scenes.stage_end("youtube upload", t0)
    elif not required.get("yt"):
        print("YouTube not required for this job")

    if skip_disabled(required):
        job["required_uploads"] = required
        _save(st)

    if required.get("fb") and not job.get("fb_video_id"):
        if job.get("fb_upload_uncertain"):
            print("Facebook upload remains uncertain; automatic retry blocked")
        else:
            t0 = scenes.stage("facebook upload")
            try:
                orchestrator.upload_one("facebook", job, final, st, _save)
            except (QuotaStop, PermanentError):
                raise
            except Exception as e:
                _log_upload_error("facebook", job, e)
                print("Facebook upload failed, continuing:", repr(e)[:150])
            _save(st)
            scenes.stage_end("facebook upload", t0)
    elif not required.get("fb"):
        print("Facebook not required for this job")

    if required.get("tt") and not job.get("tiktok_done"):
        if job.get("tiktok_upload_uncertain"):
            print("TikTok upload remains uncertain; automatic retry blocked")
        else:
            t0 = scenes.stage("tiktok inbox upload")
            try:
                orchestrator.upload_one("tiktok", job, final, st, _save)
            except (QuotaStop, PermanentError):
                raise
            except Exception as e:
                print("TikTok upload failed, continuing:", repr(e)[:150])
            _save(st)
            scenes.stage_end("tiktok inbox upload", t0)
    elif not required.get("tt"):
        print("TikTok not required for this job")

    if required.get("ig") and not job.get("ig_media_id"):
        if job.get("ig_publish_uncertain"):
            print("Instagram delivery remains uncertain; automatic retry blocked")
        else:
            t0 = scenes.stage("instagram reels upload")
            # مابنصفّرش ig_upload_uncertain هنا: العلامة دي سجل محاولة رفع
            # سابقة، ومسحها قبل أي دليل جديد بيضيّع السجل لو العملية ماتت.
            # deliver() بيتعامل معاها بنفسه: True قبل الرفع، وFalse بعد نتيجة
            # مؤكدة بس.
            ig_deliver(job, required, final, st, cfg=cfg, save=_save)
            scenes.stage_end("instagram reels upload", t0)
    elif not required.get("ig"):
        print("Instagram not required for this job")

    # الغلاف مستقل، وفشله مايعيدش رفع الفيديو
    if job.get("video_id") and not job.get("thumb_done"):
        job["thumb_pending"] = True
        _save(st)
        job["thumb_done"] = bool(hooks.set_thumbnail(job, job["video_id"]))
        job["thumb_pending"] = not job["thumb_done"]
        _save(st)


SCRIPT_GATE_MAX = 2     # أكتر من كده اقتباسات بلا مصدر = وقفة بشرية


def unsourced_citations(data):
    """اقتباسات شرعية (حديث/آية) بلا مصدر في نفس الجملة."""
    from autovideo.script import religious
    return [i for i in religious.violations(data)
            if i.get("kind") in ("hadith", "verse")]


def script_gate(job, cfg=None, st=None, save=None, log=print):
    """أكتر من SCRIPT_GATE_MAX اقتباس بلا مصدر: المهمة بتفضل واقفة.

    البوابة مابتعدّيش مرة وخلاص: كل تشغيل بيرجع يلاقي نفس الاقتباسات بلا
    مصدر فيقف تاني، والتشغيل المجدول بيرجع أحمر. اللي بيفتحها حاجتين بس:
    النص يتصلّح ويبقى مصدره معاه، أو موافقة بشرية متسجلة في المهمة نفسها
    (script_gate_approved). الحارس الشرعي مش بديل عنها.
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        limit = int(cfg.get("script_gate_max_unsourced", SCRIPT_GATE_MAX))
    except (TypeError, ValueError):
        limit = SCRIPT_GATE_MAX
    issues = unsourced_citations(job)
    if len(issues) <= limit:
        # النص بقى مصدره معاه: الموافقة القديمة بتتشال عشان ما تبقاش مفتاح دايم
        if job.pop("script_gate_approved", None) is not None and st is not None and save is not None:
            save(st)
        return False
    approved = job.get("script_gate_approved")
    if approved:
        log("SCRIPT GATE: approved by hand at %s - %d unsourced citations accepted for this job"
            % (str((approved or {}).get("at") or "unknown"), len(issues)), flush=True)
        return False
    log("SCRIPT GATE: %d unsourced citations - waiting for review" % len(issues),
        flush=True)
    for i in issues[:5]:
        log("  - [%s] %s" % (i.get("kind"), str(i.get("sentence"))[:90]), flush=True)
    job["script_gate_shown"] = True
    job["script_gate_issues"] = len(issues)
    try:
        print(review.review_text(job), flush=True)
        path = review.write(job)
        print("Script saved for review: %s" % path, flush=True)
    except Exception as e:
        print("Could not write the review file:", repr(e)[:150], flush=True)
    if st is not None and save is not None:
        save(st)
    log("SCRIPT GATE: the job is kept and every run refuses it until the script passes "
        "or someone approves it by hand (AV_APPROVE_UNSOURCED=1)", flush=True)
    return True


def _find_uploaded(job):
    """هل الفيديو موجود فعلاً على القناة؟ (لحل علامة "مش عارفين" في يوتيوب)."""
    from autovideo.publish.youtube import find_uploaded, yt_headers
    return find_uploaded(yt_headers(), job.get("title", ""))


# أسماء المنصات ومفاتيح حالتها في state.json: من غير الجدول ده رسالة الفشل
# بتقول "منصة مش مرفوعة" من غير اسمها ولا سببها.
PLATFORM_LABEL = {"yt": "YouTube", "fb": "Facebook", "tt": "TikTok", "ig": "Instagram"}
PLATFORM_ID = {"yt": "video_id", "fb": "fb_video_id", "tt": "tiktok_done",
               "ig": "ig_media_id"}
PLATFORM_UNCERTAIN = {"yt": "yt_upload_uncertain", "fb": "fb_upload_uncertain",
                      "tt": "tiktok_upload_uncertain", "ig": "ig_publish_uncertain"}
PLATFORM_FULL = {"yt": "youtube", "fb": "facebook", "tt": "tiktok", "ig": "instagram"}


def last_upload_error(platform, job):
    """آخر سبب رفع مسجّل للمنصة دي (upload_errors.jsonl)، لو موجود."""
    full = PLATFORM_FULL.get(platform, platform)
    title = (job.get("title") or "")[:120]
    try:
        rows = upload_log.tail_errors(200)
    except Exception:
        return ""
    for rec in reversed(rows):
        if str(rec.get("platform") or "") != full:
            continue
        if title and rec.get("title") and str(rec.get("title")) != title:
            continue
        why = str(rec.get("body") or rec.get("reason") or "").strip()
        if why:
            return why[:300]
    return ""


def skip_disabled(required, log=print):
    """منصة مقفولة بالإعداد تتشال من المطلوب بدل ما تتسجل فشل.

    مقفول بالإعداد = تخطي، حاول وفشل = فشل. الدالة بتعدّل required في
    مكانه (وهو نفسه job["required_uploads"]) عشان platform_complete
    وpublish_gaps يشوفوا نفس الحقيقة. النداء التاني مابيعملش حاجة.
    """
    if not (required or {}).get("fb"):
        return False
    if not facebook_publish.disabled():
        return False
    log(facebook_publish.FACEBOOK_SKIP_LINE)
    required["fb"] = False
    return True


def publish_gaps(job):
    """المنصات المطلوبة اللي ملهاش منشور: [(اسم المنصة، السبب)].

    منصة مش مطلوبة في المهمة دي مابتظهرش هنا: تخطيها مش فشل.
    """
    required = job.get("required_uploads") or {}
    if not isinstance(required, dict):
        return []
    gaps = []
    for platform in ("yt", "fb", "tt", "ig"):
        if not required.get(platform):
            continue
        if job.get(PLATFORM_ID[platform]):
            continue
        if job.get(PLATFORM_UNCERTAIN[platform]):
            why = "الرفع ممكن يكون نجح - راجع المنصة قبل أي إعادة"
        else:
            why = last_upload_error(platform, job) or "مفيش معرّف منشور بعد محاولة الرفع"
        gaps.append((PLATFORM_LABEL[platform], why))
    return gaps


def cli():
    """نقطة التشغيل الحقيقية: python -m autovideo.pipeline.build.

    الموديول ده كان من غير بلوك __main__ خالص، فالسطر اللي اللوحة بتشغله
    (panel/jobs.py) واللي في README كان بيستورد الموديول ويخرج بكود 0 من
    غير ما ينفّذ أي حاجة. الدالة دي هي اللي بتوصل لـ main() فعلاً.

    كود الخروج: 0 لو المهمة خلصت أو وقفت عند حالة معروفة، و1 لو فيه خطأ غير
    متوقع أو لو منصة مطلوبة خلصت من غير نشر (تشغيل أخضر من غير نشر ممنوع).
    الخطأ بيتطبع في سطر واحد عشان يبان في لوج اللوحة أو الكرون بدل الخروج
    الصامت.
    """
    try:
        # الطبع سطر بسطر: من غير كده اللوج بيفضل فاضي لما التشغيل بيتقطع
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    try:
        result = main()
    except SystemExit:
        raise
    except PermanentError as e:
        # hold_before_upload مش فشل: المستخدم طالب وقفة قبل الرفع، وmain
        # نفسها طبعت سطر HOLD.
        if str(e) == "hold_before_upload":
            return 0
        print("BUILD FAILED: PermanentError: " + str(e)[:1500], flush=True)
        close_run_after_failure("PermanentError")
        return 1
    except BaseException as e:
        print("BUILD FAILED: %s: %s" % (type(e).__name__, str(e)[:1500]), flush=True)
        close_run_after_failure(type(e).__name__)
        return 1

    # تشغيل أخضر اللي بيخلّي منصة مطلوبة من غير نشر هو بالظبط اللي مينفعش
    # يعدّي: منصة مش مطلوبة بتتخطى وبتفضل خضرا، والمطلوبة بتفشل التشغيل.
    if result == "PREP_READY":
        # تجهيز ناجح: مفيش رفع عن قصد، وده مش فشل ولا نشر ناقص.
        return 0
    if result == "SCRIPT":
        # تشغيل مجدول واقف على بوابة نصوص: مايمرّش أخضر عشان محدش يفتكره نجح
        if os.environ.get("GITHUB_EVENT_NAME") == "schedule":
            print("SCRIPT GATE: scheduled run refused - unsourced citations with no human "
                  "approval; nothing is built and nothing is published", flush=True)
            return 1
        return 0
    if result == "INCOMPLETE":
        try:
            job = (state.load() or {}).get("job") or {}
        except Exception:
            job = {}
        gaps = publish_gaps(job)
        if gaps:
            print("PUBLISH INCOMPLETE: " + "; ".join(
                "%s - %s" % (name, why) for name, why in gaps), flush=True)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(cli())
