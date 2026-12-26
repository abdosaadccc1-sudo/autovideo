#!/usr/bin/env python3
"""تشغيل كامل للخط: من مهمة جديدة لحد التسليم، بكل حاجة وهمية.

ده الاختبار اللي بيضمن إن الترتيب والحراسة (فحص الاكتمال، منع إعادة المحاولة،
تسجيل السجل) شغالين زي النسخة القديمة، من غير نت ولا ffmpeg.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import config, history, state
from autovideo.errors import PermanentError
from autovideo.pipeline import build
from autovideo.script import factcheck

SCRIPT = {"topic": "موضوع تجريبي (Test topic)", "title": "عنوان",
          "thumb_text": "غلاف", "description": "وصف", "tags": ["t"],
          "hashtags": ["#t"],
          "scenes": [{"chapter": "أ", "narration": "مشهد ١",
                      "image_prompt": "a", "search_query": "a"},
                     {"chapter": "ب", "narration": "مشهد ٢",
                      "image_prompt": "b", "search_query": "b"}]}


class BuildWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.work = os.path.join(self.base, "work")
        os.makedirs(self.work)
        self._orig = (config.BASE, config.WORK, config.CUSTOM_CFG, config.CUSTOM_FILE,
                      history.HIST_FILE, state.STATE_FILE,
                      build.media_images.make_image, build.media_audio.make_audio_edge,
                      build.media_video.make_clip, build.media_video.concat,
                      build.media_video.check_video, build._assert_clips, build.orchestrator.upload_one,
                      build.notify)
        config.BASE = self.base
        config.WORK = self.work
        config.CUSTOM_FILE = os.path.join(self.base, "custom_settings.json")
        history.HIST_FILE = os.path.join(self.base, "history.json")
        state.STATE_FILE = os.path.join(self.base, "state.json")
        self.notified = []
        build.notify = lambda *a, **k: self.notified.append(a)

        def make_image(i, scene, work=None, cfg=None, style=None, providers=None):
            open(os.path.join(self.work, "%d.jpg" % i), "wb").write(b"x" * 5000)

        def make_audio(i, scene, work=None, **kw):
            open(os.path.join(self.work, "%d.mp3" % i), "wb").write(b"x" * 5000)

        def make_clip(i, work=None, cfg=None, fallback_fn=None):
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
        # المقاطع هنا بايتات مش فيديو حقيقي؛ فحص ما قبل الدمج ليه اختباره
        build._assert_clips = lambda *a, **k: None
        self.uploaded = []

        def upload_one(platform, job, path, st, save_cb, max_attempts=3):
            self.uploaded.append(platform)
            {"youtube": "video_id", "facebook": "fb_video_id"}.get(platform)
            if platform == "youtube":
                job["video_id"] = "yt-1"
            if platform == "facebook":
                job["fb_video_id"] = "fb-1"
            return True

        build.orchestrator.upload_one = upload_one

    def tearDown(self):
        (config.BASE, config.WORK, config.CUSTOM_CFG, config.CUSTOM_FILE,
         history.HIST_FILE, state.STATE_FILE,
         build.media_images.make_image, build.media_audio.make_audio_edge,
         build.media_video.make_clip, build.media_video.concat, build.media_video.check_video,
         build._assert_clips, build.orchestrator.upload_one, build.notify) = self._orig
        self.tmp.cleanup()

    def hooks(self):
        return build.Hooks(
            health_check=lambda: None,
            wipe_work=lambda: None,
            save_local=lambda path, prefix: path + ".saved",
            set_thumbnail=lambda job, vid: False,
            image_providers={"cf_image": lambda p, out: True})

    def custom(self, **kw):
        base = {"topic": "موضوع تجريبي", "scenes": 2, "minutes": 1,
                "upload_yt": False, "upload_facebook": False,
                "upload_tiktok": False, "upload_instagram": False,
                "save_local": False}
        base.update(kw)
        config.CUSTOM_CFG = base
        # نفس اللي اللوحة بتعمله: الإعدادات بتتكتب على القرص، والمهمة بتقراها.
        with open(config.CUSTOM_FILE, "w", encoding="utf-8") as f:
            json.dump(base, f, ensure_ascii=False)
        return base

    def run_build(self, do_upload=True, stage=None):
        # الوركفلو بيحط AV_STAGE من الـinput، والاختبار ده بيمتحن المسار الكامل:
        # لو الـenv اتسرّب هنا البناء بيرجع SCRIPT بدل ما يكمّل. الاختبار اللي
        # عايز المرحلة دي بيطلبها بنفسه بـstage.
        os.environ.pop("AV_STAGE", None)
        if stage:
            os.environ["AV_STAGE"] = stage
        st = {"used_topics": [], "job": None}
        # الفحص النهائي بيقرا فيديو حقيقي؛ هنا الدمج نفسه بديل، فبنعدّيه.
        orig = build.verify.verify_final
        build.verify.verify_final = lambda *a, **k: True
        # بوابة الموضوع بتسأل ويكيبيديا. الاختبار ده عن الترتيب مش عن البحث،
        # وموضوعه الوهمي «موضوع تجريبي» مابيلاقيش مقال مطابق، فبنحط المقال
        # بنفسه: الحارس بقى بيلزم أول كلمة معنى تكون في عنوان المقال.
        orig_wiki = factcheck.wiki_context
        factcheck.wiki_context = lambda topic, http=None, log=print: [
            {"title": "موضوع تجريبي", "text": "موضوع تجريبي للاختبار",
             "extract": "موضوع تجريبي للاختبار",
             "url": "https://ar.wikipedia.org/wiki/x"}]
        try:
            # الميديا هنا بايتات وهمية، فمدة التعليق بتتقاس صفر: بوابة القِصر
            # ليها اختبارها الحقيقي في test_gates
            return build.main(hooks=self.hooks(),
                              cfg={"scenes": 2, "proofread": False, "words": 60,
                                   "allow_short_video": True},
                              st=st, gemini_fn=lambda p: dict(SCRIPT),
                              do_upload=do_upload), st
        finally:
            build.verify.verify_final = orig
            factcheck.wiki_context = orig_wiki
            os.environ.pop("AV_STAGE", None)

    def test_a_mixed_voice_video_does_not_publish(self):
        orig = build.mixed_voice_scenes
        build.mixed_voice_scenes = lambda job: [7]
        try:
            with self.assertRaises(PermanentError) as ctx:
                self.run_build(do_upload=True)
        finally:
            build.mixed_voice_scenes = orig
        self.assertIn("فيديو بصوتين", str(ctx.exception))
        self.assertIn("7", str(ctx.exception))

    def test_a_mixed_voice_run_does_not_teach_the_pace_model(self):
        # السرعة المقاسة في تشغيل بصوتين خليط صوتين، مش سرعة صوت واحد
        self.assertFalse(build.should_record_pace(
            {"measured_wpm": 120, "scenes": [{}, {"voice_fallback": True}]}))
        self.assertTrue(build.should_record_pace(
            {"measured_wpm": 120, "scenes": [{}, {}]}))
        self.assertFalse(build.should_record_pace({"scenes": [{}, {}]}))

    def test_a_mixed_voice_video_still_builds_when_uploads_are_off(self):
        orig = build.mixed_voice_scenes
        build.mixed_voice_scenes = lambda job: [7]
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.run_build(do_upload=False)
        finally:
            build.mixed_voice_scenes = orig
        self.assertIn("SUMMARY: MIXED VOICE", out.getvalue())

    def test_script_stage_stops_before_any_video_work(self):
        self.custom()
        result, st = self.run_build(do_upload=False, stage="script")
        self.assertEqual(result, "SCRIPT")
        self.assertEqual(len(st["job"]["scenes"]), 2)
        self.assertFalse(st["job"].get("final"))
        self.assertFalse(st["job"].get("uploaded"))
        # مفيش أي شغل صور اتعمل
        self.assertFalse(os.path.exists(os.path.join(self.work, "0.jpg")))
        path = os.path.join(self.base, "script_review.md")
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("مشهد ١", body)
        self.assertIn("موضوع تجريبي", body)

    def test_full_run_without_uploads_reaches_success_and_records_history(self):
        self.custom()
        result, st = self.run_build(do_upload=False)
        self.assertEqual(result, "SUCCESS")
        self.assertTrue(st["job"]["uploaded"])
        self.assertTrue(st["job"]["final"])
        recs = history.load()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["title"], "عنوان")
        self.assertEqual(recs[0]["want"], {"yt": False, "fb": False,
                                           "tt": False, "ig": False})
        self.assertTrue(any("اكتملت المهمة" in str(a) for a in self.notified))

    def test_uploading_to_youtube_finishes_the_job_while_facebook_is_disabled(self):
        # فيسبوك مقفول بالإعداد: بيتشال من المطلوب، مابيتحاولش، والتشغيل يخلص أخضر.
        orig = build.facebook_publish.FACEBOOK_DISABLED
        build.facebook_publish.FACEBOOK_DISABLED = True
        try:
            self.custom(upload_yt=True, upload_facebook=True, save_local=True)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                result, st = self.run_build(do_upload=True)
        finally:
            build.facebook_publish.FACEBOOK_DISABLED = orig
        self.assertEqual(result, "SUCCESS")
        self.assertEqual(self.uploaded, ["youtube"])
        self.assertFalse(st["job"]["required_uploads"]["fb"])
        self.assertIn(build.facebook_publish.FACEBOOK_SKIP_LINE, out.getvalue())
        self.assertEqual(st["job"]["video_id"], "yt-1")
        self.assertNotIn("fb_video_id", st["job"])
        self.assertTrue(st["job"]["saved_file"].endswith(".saved"))

    def test_uploading_to_youtube_and_facebook_finishes_the_job(self):
        # لما فيسبوك يرجع يشتغل، المنصتين بيتحاولوا زي الأول.
        orig = build.facebook_publish.FACEBOOK_DISABLED
        build.facebook_publish.FACEBOOK_DISABLED = False
        try:
            self.custom(upload_yt=True, upload_facebook=True, save_local=True)
            result, st = self.run_build(do_upload=True)
        finally:
            build.facebook_publish.FACEBOOK_DISABLED = orig
        self.assertEqual(result, "SUCCESS")
        self.assertEqual(self.uploaded, ["youtube", "facebook"])
        self.assertEqual(st["job"]["video_id"], "yt-1")
        self.assertEqual(st["job"]["fb_video_id"], "fb-1")
        self.assertTrue(st["job"]["saved_file"].endswith(".saved"))

    def test_missing_scene_stops_before_concat(self):
        self.custom()
        def make_clip(i, work=None, cfg=None, fallback_fn=None):
            if i == 1:
                raise RuntimeError("clip failed")
            open(os.path.join(self.work, "%d.mp4" % i), "wb").write(b"x" * 60000)
        build.media_video.make_clip = make_clip
        with self.assertRaises(RuntimeError) as ctx:
            self.run_build(do_upload=False)
        self.assertIn("scenes incomplete", str(ctx.exception))

    def test_incomplete_upload_does_not_record_history(self):
        self.custom(upload_yt=True)
        build.orchestrator.upload_one = lambda *a, **k: False
        result, st = self.run_build(do_upload=True)
        self.assertEqual(result, "INCOMPLETE")
        self.assertFalse(st["job"]["uploaded"])
        self.assertEqual(history.load(), [])
        self.assertTrue(any("غير مكتملة" in str(a) for a in self.notified))


class CutLengthTests(unittest.TestCase):
    """القص لعدد مشاهد أقل لازم يقول كام ثانية اترمت."""

    def test_a_scene_cap_below_the_target_is_called_out(self):
        job = {"requested_secs": 210.0,
               "scenes": [{"narration": "كلمة " * 10} for _ in range(2)]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            build.note_cut_length(job, {}, {}, 2, 21)
        out = buf.getvalue()
        self.assertIn("QUICK MODE: the 2 scenes left carry about", out)
        self.assertIn("SHORT VIDEO", out)
        self.assertEqual(job["short_video"]["cause"], "scene cap 2 of 21")

    def test_a_cut_that_still_fills_the_target_is_only_reported(self):
        job = {"requested_secs": 10.0,
               "scenes": [{"narration": "كلمة " * 10} for _ in range(2)]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            build.note_cut_length(job, {}, {}, 2, 3)
        self.assertIn("QUICK MODE: the 2 scenes left carry about", buf.getvalue())
        self.assertNotIn("short_video", job)


class PublishGateTests(unittest.TestCase):
    """نص ما اتفحصش مش بينشر، والفيديو بيتعمل عادي."""

    def test_a_skipped_fact_check_blocks_every_upload(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            do_upload, unchecked = build.publish_gate(
                {"fact_check_skipped": "no usable response after 3 attempts"},
                True)
        self.assertFalse(do_upload)
        self.assertTrue(unchecked)
        self.assertIn("PUBLISH BLOCKED: fact-check was skipped", buf.getvalue())

    def test_a_checked_script_publishes_as_asked(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            do_upload, unchecked = build.publish_gate({}, True)
        self.assertTrue(do_upload)
        self.assertFalse(unchecked)
        self.assertEqual(buf.getvalue(), "")

    def test_publish_false_stays_false_even_when_checked(self):
        do_upload, unchecked = build.publish_gate({}, False)
        self.assertFalse(do_upload)
        self.assertFalse(unchecked)


if __name__ == "__main__":
    unittest.main(verbosity=2)
