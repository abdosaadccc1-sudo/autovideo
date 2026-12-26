#!/usr/bin/env python3
"""حقن أعطال حقيقية: كل اختبار بيمثّل فشل بيحصل فعلاً في التشغيل.

القاعدة في كل اختبار: نقول اللي ممنوع يحصل (نشر مكرر، سجل ضايع، نجاح ساكت)
واللي لازم يحصل بدله. الاختبارات دي مش عن المسار السعيد.
"""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import helpers  # noqa: F401

import requests

from autovideo import config, errors, history, state, uncertain
from autovideo.errors import PermanentError
from autovideo.pipeline import build
from autovideo.publish import orchestrator
from autovideo.script import factcheck
from autovideo.script import writer

SCRIPT = {"topic": "موضوع تجريبي (Test topic)", "title": "عنوان",
          "thumb_text": "غلاف", "description": "وصف", "tags": ["t"],
          "hashtags": ["#t"],
          "scenes": [{"chapter": "أ", "narration": "مشهد ١",
                      "image_prompt": "a", "search_query": "a"},
                     {"chapter": "ب", "narration": "مشهد ٢",
                      "image_prompt": "b", "search_query": "b"}]}


class Harness(unittest.TestCase):
    """نفس شبكة test_build_wiring، وبنضيف حقن الأعطال في المراحل."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.work = os.path.join(self.base, "work")
        os.makedirs(self.work)
        self._orig = (config.BASE, config.WORK, config.CUSTOM_CFG, config.CUSTOM_FILE,
                      history.HIST_FILE, state.STATE_FILE,
                      build.media_images.make_image, build.media_audio.make_audio_edge,
                      build.media_video.make_clip, build.media_video.concat,
                      build.media_video.check_video, build._assert_clips,
                      orchestrator.FUNCS, orchestrator.time.sleep,
                      orchestrator.notify_upload_failure, orchestrator.log_upload_error,
                      build.notify, build.verify.verify_final)
        config.BASE = self.base
        config.WORK = self.work
        config.CUSTOM_FILE = os.path.join(self.base, "custom_settings.json")
        history.HIST_FILE = os.path.join(self.base, "history.json")
        state.STATE_FILE = os.path.join(self.base, "state.json")
        self.notified = []
        self.upload_errors = []
        self.uploads = []
        build.notify = lambda *a, **k: self.notified.append(a)
        orchestrator.time.sleep = lambda s: None
        orchestrator.notify_upload_failure = lambda *a, **k: self.notified.append(a)
        orchestrator.log_upload_error = (
            lambda platform, job, status, kind, msg="": self.upload_errors.append(
                (platform, kind, msg)))
        build.verify.verify_final = lambda *a, **k: True
        # بوابة الموضوع بتسأل ويكيبيديا الحقيقية، والموضوع الوهمي
        # «موضوع تجريبي» مابيلاقيش مقال مطابق (والحارس بقى بيلزم أول كلمة
        # معنى تكون في عنوان المقال). الاختبارات دي عن الأعطال، فبنحط
        # المقال بنفسه عشان البوابة تعدّي.
        self._orig_wiki = factcheck.wiki_context
        factcheck.wiki_context = lambda topic, http=None, log=print: [
            {"title": "موضوع تجريبي", "text": "موضوع تجريبي للاختبار",
             "extract": "موضوع تجريبي للاختبار",
             "url": "https://ar.wikipedia.org/wiki/x"}]
        self.fail_image = None      # رقم المشهد اللي صورته تفشل
        self.fail_audio = None      # رقم المشهد اللي صوته يفشل
        self.fail_clip = None       # استثناء يرميه make_clip
        self.clips_need_images = False   # المقطع الحقيقي محتاج صورة المشهد
        self.gemini_calls = 0
        self.thumb_calls = []

        def make_image(i, scene, work=None, cfg=None, style=None, providers=None):
            if self.fail_image is not None and i == self.fail_image:
                raise RuntimeError("image provider failed for scene %d" % (i + 1))
            open(os.path.join(self.work, "%d.jpg" % i), "wb").write(b"x" * 5000)

        def make_audio(i, scene, work=None, **kw):
            if self.fail_audio is not None and i == self.fail_audio:
                raise RuntimeError("tts failed for scene %d" % (i + 1))
            open(os.path.join(self.work, "%d.mp3" % i), "wb").write(b"x" * 5000)

        def make_clip(i, work=None, cfg=None, fallback_fn=None):
            if self.fail_clip is not None:
                raise self.fail_clip
            if self.clips_need_images and not os.path.exists(
                    os.path.join(self.work, "%d.jpg" % i)):
                raise RuntimeError("clip needs the scene image (scene %d)" % (i + 1))
            open(os.path.join(self.work, "%d.mp4" % i), "wb").write(b"x" * 60000)

        def concat(job, work=None, cfg=None, image_fn=None):
            p = os.path.join(self.work, "final.mp4")
            open(p, "wb").write(b"x" * 200000)
            return p

        build.media_images.make_image = make_image
        build.media_audio.make_audio_edge = make_audio
        build.media_video.make_clip = make_clip
        build.media_video.concat = concat
        build.media_video.check_video = lambda *a, **k: None
        build._assert_clips = lambda *a, **k: None

    def tearDown(self):
        (config.BASE, config.WORK, config.CUSTOM_CFG, config.CUSTOM_FILE,
         history.HIST_FILE, state.STATE_FILE,
         build.media_images.make_image, build.media_audio.make_audio_edge,
         build.media_video.make_clip, build.media_video.concat,
         build.media_video.check_video, build._assert_clips,
         orchestrator.FUNCS, orchestrator.time.sleep,
         orchestrator.notify_upload_failure, orchestrator.log_upload_error,
         build.notify, build.verify.verify_final) = self._orig
        factcheck.wiki_context = self._orig_wiki
        self.tmp.cleanup()

    # ---- أدوات ----

    def uploader(self, platform, result=None, exc=None, flag=None, sid=None):
        """بديل رافع المنصة: بيرمي استثناء، أو يعلّم "مش عارفين"، أو ينجح."""
        def _fn(job, path, st=None, save_callback=None, **kw):
            self.uploads.append(platform)
            if flag:
                # زي الرافع الحقيقي: بيسجّل "مش عارفين" قبل ما يرمي
                job[flag] = True
                (save_callback or state.save)(st)
            if exc is not None:
                raise exc
            if sid:
                job[{"youtube": "video_id", "facebook": "fb_video_id",
                     "tiktok": "tiktok_done"}.get(platform, "video_id")] = sid
            return True if result is None else result
        return _fn

    def hooks(self, thumb=None):
        def _thumb(job, vid):
            self.thumb_calls.append(vid)
            return bool(thumb(job, vid)) if thumb else False
        return build.Hooks(
            health_check=lambda: None,
            wipe_work=lambda: None,
            save_local=lambda path, prefix: path + ".saved",
            set_thumbnail=_thumb,
            image_providers={"cf_image": lambda p, out: True})

    def custom(self, **kw):
        base = {"topic": "موضوع تجريبي", "scenes": 2, "minutes": 1,
                "upload_yt": False, "upload_facebook": False,
                "upload_tiktok": False, "upload_instagram": False,
                "save_local": False}
        base.update(kw)
        config.CUSTOM_CFG = base
        with open(config.CUSTOM_FILE, "w", encoding="utf-8") as f:
            json.dump(base, f, ensure_ascii=False)
        return base

    def run_build(self, st=None, thumb=None, do_upload=True, quiet=True):
        st = {"used_topics": [], "job": None} if st is None else st

        def gemini(prompt):
            self.gemini_calls += 1
            return dict(SCRIPT)

        buf = io.StringIO()
        ctx = contextlib.redirect_stdout(buf) if quiet else contextlib.nullcontext()
        with ctx:
            result = build.main(hooks=self.hooks(thumb),
                                # الميديا وهمية فمدة التعليق صفر: بوابة القِصر
                                # ليها اختبارها في test_gates
                                cfg={"scenes": 2, "proofread": False, "words": 60,
                                     "allow_short_video": True},
                                st=st, gemini_fn=gemini, do_upload=do_upload)
        return result, st, buf.getvalue()

    def saved_state(self):
        with open(state.STATE_FILE, encoding="utf-8") as f:
            return json.load(f)


class UploadFailureTests(Harness):
    """الشبكة بتقع أثناء الرفع، أو بعد نجاحه وقبل تسجيل المعرّف."""

    def test_network_dies_during_the_upload(self):
        # ممنوع: يتسجل فيديو مرفوع، أو المهمة تتقفل كنجاح
        self.custom(upload_yt=True)
        orchestrator.FUNCS = {"youtube": self.uploader(
            "youtube", exc=requests.ConnectionError("network down"))}
        result, st, _out = self.run_build()
        self.assertEqual(self.uploads.count("youtube"), 3, "إعادة محاولة عادية")
        self.assertNotEqual(result, "SUCCESS")
        self.assertFalse(st["job"].get("video_id"))
        self.assertFalse(st["job"].get("uploaded"))
        # ولا علامة "مش عارفين": الطلب مخرجش، فإعادة المحاولة آمنة
        self.assertFalse(st["job"].get("yt_upload_uncertain"))

    def test_network_dies_after_the_upload_but_before_the_id_is_saved(self):
        # ممنوع: إعادة محاولة تنشر الفيديو مرتين
        self.custom(upload_yt=True)
        orchestrator.FUNCS = {"youtube": self.uploader(
            "youtube", exc=requests.ConnectionError("dropped after send"),
            flag="yt_upload_uncertain")}
        result, st, _out = self.run_build()
        self.assertEqual(self.uploads.count("youtube"), 1,
                         "علامة اللايقين لازم تمنع أي إعادة محاولة")
        self.assertNotEqual(result, "SUCCESS")
        self.assertTrue(st["job"].get("yt_upload_uncertain"))
        self.assertFalse(st["job"].get("video_id"))
        self.assertTrue(any(k == "uncertain_no_retry" for _p, k, _m in self.upload_errors))

    def test_an_expired_token_mid_publish_is_not_a_duplicate(self):
        # 401 نهائي: ممنوع إعادة محاولة، وممنوع علامة لايقين (الطلب اترفض)
        self.custom(upload_yt=True)
        orchestrator.FUNCS = {"youtube": self.uploader(
            "youtube", exc=PermanentError("HTTP 401 invalid_grant"))}
        result, st, _out = self.run_build()
        self.assertEqual(self.uploads.count("youtube"), 1)
        self.assertNotEqual(result, "SUCCESS")
        self.assertFalse(st["job"].get("yt_upload_uncertain"))
        self.assertFalse(st["job"].get("video_id"))

    def test_a_job_with_an_unconfirmed_upload_is_resumed_without_republishing(self):
        self.custom(upload_ig=True)
        called = []
        orig = build.ig_deliver
        build.ig_deliver = lambda job, required, final, st, cfg=None, save=None: (
            called.append(1) or "ig-1")
        try:
            st = {"used_topics": [], "job": {
                "topic": "قديمة", "title": "عنوان", "scenes": SCRIPT["scenes"],
                "started_at": time.time(), "attempts": 1, "uploaded": False,
                "ig_publish_uncertain": True, "required_uploads": {"ig": True}}}
            result, st, out = self.run_build(st=st)
        finally:
            build.ig_deliver = orig
        self.assertEqual(called, [], "ممنوع أي محاولة نشر تانية")
        self.assertIn("Instagram delivery remains uncertain", out)
        self.assertTrue(st["job"].get("ig_publish_uncertain"))

    def test_the_instagram_upload_flag_survives_a_failed_attempt(self):
        # الترتيب الصح: العلامة القديمة تفضل True لحد نتيجة مؤكدة. لو اتمسحت
        # في أول المحاولة الجديدة، موت العملية بيفقد سجل رفع سابق.
        from autovideo.publish import instagram
        job = {"ig_upload_uncertain": True, "drive_cleanup_pending": True,
               "title": "عنوان"}
        saved = []
        with self.assertRaises(instagram.InstagramUploadError):
            instagram.deliver(job, os.path.join(self.work, "final.mp4"),
                              {"job": job}, {}, save_callback=saved.append)
        self.assertTrue(job.get("ig_upload_uncertain"),
                        "FINDING: العلامة اتمسحت قبل أي دليل جديد")
        self.assertTrue(saved, "أي تغيير في العلامة لازم يتسجل على القرص")

    def test_an_unconfirmed_job_is_never_discarded(self):
        # المهمة القديمة اللي نتيجتها مش معروفة هي السجل الوحيد
        st = {"job": {"topic": "قديمة", "started_at": time.time() - 400 * 3600,
                      "attempts": 99, "uploaded": False,
                      "ig_publish_uncertain": True}}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            discarded = build._discard_stale_job(st, self.work)
        self.assertFalse(discarded)
        self.assertIsNotNone(st["job"], "المهمة لازم تفضل في الحالة")
        self.assertIn("unconfirmed", buf.getvalue())

    def test_a_stale_job_without_uncertainty_is_still_discarded(self):
        st = {"job": {"topic": "قديمة", "started_at": time.time() - 400 * 3600,
                      "attempts": 99, "uploaded": False}}
        with contextlib.redirect_stdout(io.StringIO()):
            discarded = build._discard_stale_job(st, self.work)
        self.assertTrue(discarded)
        self.assertIsNone(st["job"])


class InterruptionTests(Harness):
    """العملية بتتقفل في النص، أو التشغيل بيتكرر."""

    def test_a_killed_process_leaves_the_job_resumable(self):
        self.custom()
        self.fail_clip = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_build()
        on_disk = self.saved_state()
        self.assertIsNotNone(on_disk.get("job"), "المهمة لازم تفضل محفوظة")
        self.assertFalse(on_disk["job"].get("uploaded"))
        self.assertFalse(on_disk["job"].get("video_id"))
        self.assertFalse(on_disk["run"].get("finished"), "التشغيل ما اتقفلش كنجاح")
        # تشغيل تاني بيكمّل نفس المهمة، مش موضوع جديد
        self.fail_clip = None
        before = self.gemini_calls
        result, st, _out = self.run_build(st=on_disk, do_upload=False)
        self.assertEqual(result, "SUCCESS")
        self.assertEqual(self.gemini_calls, before, "مفيش سكربت جديد اتعمل")

    def test_a_scheduled_rerun_with_an_unfinished_job_is_refused(self):
        st = {"used_topics": [], "job": {"topic": "قديمة", "uploaded": False,
                                         "scenes": SCRIPT["scenes"]},
              "run": {"id": "run-1", "finished": False}}
        self.custom()
        os.environ["GITHUB_EVENT_NAME"] = "schedule"
        try:
            with self.assertRaises(PermanentError) as ctx:
                self.run_build(st=st)
        finally:
            os.environ.pop("GITHUB_EVENT_NAME", None)
        self.assertIn("مهمة مفتوحة", str(ctx.exception))
        self.assertEqual(self.uploads, [], "ممنوع أي رفع في الحالة دي")

    def test_two_runs_at_once_cannot_both_publish(self):
        st = {"used_topics": [], "job": {"topic": "قديمة", "uploaded": False,
                                         "scenes": SCRIPT["scenes"]},
              "run": {"id": "run-1", "finished": False}}
        self.assertNotEqual(state.mid_job_reason(st, "run-2"), "",
                            "التشغيل التاني لازم يترفض")
        from autovideo.pipeline import job as job_mod
        with self.assertRaises(PermanentError):
            job_mod.new_job(st, lambda s: None, custom=self.custom(),
                            cfg={"scenes": 2})

    def test_state_restored_from_an_old_copy_is_reconciled(self):
        # نسخة قديمة من state.json مافهاش video_id، والقناة فيها الفيديو فعلاً
        job = {"title": "عنوان", "yt_upload_uncertain": True, "uncertain_since": {}}
        st = {"job": job}
        uncertain.resolve_uncertain(job, st, lambda s: None,
                                    verifiers={"yt": lambda: "yt-old"},
                                    log=lambda m: None)
        self.assertEqual(job.get("video_id"), "yt-old")
        self.assertFalse(job.get("yt_upload_uncertain"))
        # ومن غير أثر ولا verifier: يفضل محجوب لحد ما حد يشوف
        job2 = {"title": "عنوان", "yt_upload_uncertain": True,
                "uncertain_since": {"yt": time.time()}}
        uncertain.resolve_uncertain(job2, {"job": job2}, lambda s: None,
                                    verifiers={}, log=lambda m: None)
        self.assertTrue(job2.get("yt_upload_uncertain"))


class BuildFailureTests(Harness):
    """أعطال في نص البناء: قرص مليان، صورة مشهد، صوت مشهد، غلاف."""

    def test_a_full_disk_stops_the_build_without_publishing(self):
        # FINDING: السبب الأصلي (ENOSPC) بيضيع - parallel_phase بيبلعه والبناء
        # بيموت بـ"scenes incomplete: N:clip". الفشل مغلق (مفيش رفع ولا نجاح)
        # بس التشخيص بيضيع.
        self.custom(upload_yt=True)
        self.fail_clip = OSError(28, "No space left on device")
        orchestrator.FUNCS = {"youtube": self.uploader("youtube", sid="yt-1")}
        with self.assertRaises(Exception) as ctx:
            self.run_build()
        self.assertEqual(self.uploads, [], "ممنوع رفع فيديو ما اتعملش كامل")
        on_disk = self.saved_state()
        self.assertFalse(on_disk["job"].get("uploaded"))
        self.assertIn("No space left", str(ctx.exception),
                      "الرسالة لازم تسمّي السبب الحقيقي")

    def test_one_scene_image_failing_does_not_publish_a_missing_frame(self):
        # المقطع الحقيقي بيتبني من صورة المشهد، فصورة ناقصة = مقطع ناقص = توقف
        self.custom(upload_yt=True)
        self.fail_image = 1
        self.clips_need_images = True
        orchestrator.FUNCS = {"youtube": self.uploader("youtube", sid="yt-1")}
        try:
            self.run_build()
        except Exception:
            self.assertEqual(self.uploads, [], "ممنوع رفع فيديو بمشهد من غير صورة")
            return
        self.fail("البناء كمّل ورفع رغم إن مشهد 2 من غير صورة")

    def test_one_scene_audio_failing_does_not_publish_silence(self):
        self.custom(upload_yt=True)
        self.fail_audio = 1
        orchestrator.FUNCS = {"youtube": self.uploader("youtube", sid="yt-1")}
        try:
            result, st, out = self.run_build()
        except Exception:
            self.assertEqual(self.uploads, [])
            return
        self.assertEqual(len(self.uploads), 1)
        for i in range(2):
            self.assertTrue(os.path.exists(os.path.join(self.work, "%d.mp3" % i)),
                            "مشهد %d اترفع من غير صوت" % (i + 1))

    def test_thumbnail_failure_after_publish_keeps_the_video_and_retries_only_it(self):
        self.custom(upload_yt=True)
        orchestrator.FUNCS = {"youtube": self.uploader("youtube", sid="yt-1")}
        result, st, _out = self.run_build(thumb=lambda job, vid: False)
        self.assertEqual(st["job"].get("video_id"), "yt-1")
        self.assertTrue(st["job"].get("thumb_pending"))
        self.assertEqual(self.uploads, ["youtube"])
        # تشغيل تاني: الغلاف بس، ومن غير رفع تاني للفيديو
        self.uploads.clear()
        self.thumb_calls.clear()
        result, st, out = self.run_build(st=self.saved_state(),
                                         thumb=lambda job, vid: True,
                                         do_upload=False)
        self.assertEqual(self.uploads, [], "ممنوع رفع الفيديو تاني للغلاف")
        self.assertEqual(self.thumb_calls, ["yt-1"], "الغلاف بيتعاد لوحده")


if __name__ == "__main__":
    unittest.main()
