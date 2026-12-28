"""مرحلة التجهيز ومرحلة النشر: الشروط اللي بتوقف النشر قبل أي رفع.

القرار اللي بيحميه الملف ده (طلب المستخدم ٢٧ ديسمبر ٢٠٢٦): الفيديو بيتجهز قبل
المعاد، وبينشر تلقائي في المعاد من غير موافقة، وماينشرش خالص لو التجهيز فشل أو
الفيديو ناقص. أي سجل ناقص أو حالة مش مطابقة لازم توقف قبل أي نداء شبكة.
"""
import json
import os
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from autovideo import prep

PUBLISH_AT = "2026-12-28 08:30"
PREP_AT = prep.parse_publish_at(PUBLISH_AT) - timedelta(hours=10)


def _job(**kw):
    job = {
        "title": "فتية ناموا ٣٠٩ سنين",
        "topic": "قصص القرآن",
        "final": True,
        "duration": 210,
        "scenes": [{"narration": "نص"}, {"narration": "نص"}],
    }
    job.update(kw)
    return job


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.video = os.path.join(self.dir, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def test_a_finished_video_passes(self):
        self.assertEqual(prep.readiness(_job(), self.video), [])

    def test_no_job_fails(self):
        problems = prep.readiness({}, self.video)
        self.assertTrue(any("job" in p for p in problems), problems)

    def test_unfinished_video_fails(self):
        problems = prep.readiness(_job(final=False), self.video)
        self.assertTrue(any("final" in p for p in problems), problems)

    def test_already_published_fails(self):
        problems = prep.readiness(_job(video_id="abc123"), self.video)
        self.assertTrue(any("يوتيوب" in p for p in problems), problems)

    def test_skipped_fact_check_fails(self):
        problems = prep.readiness(_job(fact_check_skipped="no answer"), self.video)
        self.assertTrue(any("الحقائق" in p for p in problems), problems)

    def test_uncertain_upload_fails(self):
        problems = prep.readiness(_job(yt_upload_uncertain=True), self.video)
        self.assertTrue(any("غير مؤكد" in p for p in problems), problems)

    def test_fallback_voice_fails(self):
        job = _job()
        job["scenes"][1]["voice_fallback"] = True
        problems = prep.readiness(job, self.video)
        self.assertTrue(any("صوت بديل" in p for p in problems), problems)

    def test_missing_video_fails(self):
        problems = prep.readiness(_job(), os.path.join(self.dir, "nope.mp4"))
        self.assertTrue(any("مش موجود" in p for p in problems), problems)

    def test_tiny_video_fails(self):
        small = os.path.join(self.dir, "small.mp4")
        with open(small, "wb") as f:
            f.write(b"x" * 100)
        problems = prep.readiness(_job(), small)
        self.assertTrue(any("صغير" in p for p in problems), problems)


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def _write(self, revision=1, **kw):
        rec = prep.build_record("video", PUBLISH_AT, revision=revision,
                                run_id=kw.pop("run_id", "100%d" % revision),
                                job=kw.pop("job", _job()), video_path=self.video,
                                base=self.base, log=lambda *a: None)
        rec.update(kw)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        return rec

    def test_path_is_the_publish_date_and_slot(self):
        path = prep.record_path("video", PUBLISH_AT, base=self.base)
        self.assertTrue(path.endswith(os.path.join("prep", "2026-12-28-video.json")))

    def test_a_ready_record_says_ready(self):
        rec = self._write()
        self.assertEqual(rec["status"], "ready")
        self.assertEqual(rec["problems"], [])

    def test_a_failed_record_carries_the_reasons(self):
        rec = self._write(job=_job(final=False))
        self.assertEqual(rec["status"], "failed")
        self.assertTrue(rec["problems"])

    def test_the_highest_revision_wins(self):
        self._write(revision=1)
        self._write(revision=2)
        self.assertEqual(prep.latest("video", PUBLISH_AT, base=self.base)["revision"], 2)

    def test_another_slot_or_another_time_is_not_mixed_in(self):
        self._write()
        self.assertIsNone(prep.latest("video", "2026-12-29 08:30", base=self.base))
        self.assertIsNone(prep.latest("adhkar", PUBLISH_AT, base=self.base))

    def test_mark_published_is_written_to_the_record(self):
        rec = self._write()
        prep.mark_published(rec, {"video_id": "yt1", "fb_video_id": "fb1"},
                            base=self.base, log=lambda *a: None)
        again = prep.latest("video", PUBLISH_AT, base=self.base)
        self.assertEqual(again["published"]["video_id"], "yt1")
        self.assertEqual(again["published"]["fb_video_id"], "fb1")

    def test_mark_skipped_is_written_to_the_record(self):
        rec = self._write()
        prep.mark_skipped(rec, "الفيديو مش موجود", base=self.base, log=lambda *a: None)
        again = prep.latest("video", PUBLISH_AT, base=self.base)
        self.assertIn("مش موجود", again["skipped"]["reason"])


class GateTests(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def _write(self, revision=1, status_job=None, **kw):
        rec = prep.build_record("video", PUBLISH_AT, revision=revision,
                                run_id="555", job=status_job or _job(),
                                video_path=self.video, base=self.base,
                                log=lambda *a: None)
        rec.update(kw)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        return rec

    def _gate(self, now=None, video=None):
        # البوابة بتشتغل في المعاد نفسه؛ وقت التجهيز بدري عليها بـ١٠ ساعات.
        return prep.gate("video", PUBLISH_AT, base=self.base,
                         now=now or prep.parse_publish_at(PUBLISH_AT),
                         video_path=video)

    def test_no_record_means_no_publish(self):
        ok, reason, rec = self._gate()
        self.assertFalse(ok)
        self.assertIn("مفيش سجل تجهيز", reason)
        self.assertIsNone(rec)

    def test_a_ready_record_publishes(self):
        self._write()
        ok, reason, rec = self._gate()
        self.assertTrue(ok, reason)
        self.assertEqual(rec["run_id"], "555")

    def test_a_failed_record_never_publishes(self):
        self._write(status_job=_job(final=False))
        ok, reason, _ = self._gate()
        self.assertFalse(ok)
        self.assertIn("فشل", reason)

    def test_a_failed_newer_revision_does_not_fall_back(self):
        self._write(revision=1)
        self._write(revision=2, status_job=_job(video_id="old"))
        ok, reason, rec = self._gate()
        self.assertFalse(ok)
        self.assertEqual(rec["revision"], 2)

    def test_a_published_record_does_not_publish_again(self):
        self._write(published={"at": "2026-12-28T08:31:00+0200", "video_id": "yt1"})
        ok, reason, _ = self._gate()
        self.assertFalse(ok)
        self.assertIn("اتنشر", reason)

    def test_too_early_is_refused(self):
        self._write()
        ok, reason, _ = self._gate(now=PREP_AT - timedelta(hours=3))
        self.assertFalse(ok)
        self.assertIn("بدري", reason)

    def test_too_late_becomes_a_catch_up_publish(self):
        # قرار المستخدم ٢٧ ديسمبر ٢٠٢٦: «أي حاجة عدّى معادها تتنشر».
        # الموعد الفايت بيتنشر حالًا مع تسجيل catch_up، بدل ما يضيع اليوم.
        self._write()
        ok, reason, rec = self._gate(
            now=prep.parse_publish_at(PUBLISH_AT) + timedelta(hours=8))
        self.assertTrue(ok, reason)
        self.assertEqual(rec["catch_up"]["late_hours"], 8.0)

    def test_the_catch_up_does_not_stamp_the_record_on_disk(self):
        self._write()
        ok, _reason, rec = self._gate(
            now=prep.parse_publish_at(PUBLISH_AT) + timedelta(hours=8))
        self.assertTrue(ok)
        self.assertIn("catch_up", rec)
        self.assertNotIn("catch_up", prep.latest("video", PUBLISH_AT, self.base) or {})

    def test_a_record_without_a_run_id_is_refused(self):
        self._write(run_id="")
        ok, reason, _ = self._gate()
        self.assertFalse(ok)
        self.assertIn("رقم تشغيل", reason)

    def test_a_missing_artifact_is_refused(self):
        self._write()
        ok, reason, _ = self._gate(video=os.path.join(self.base, "nope.mp4"))
        self.assertFalse(ok)
        self.assertIn("الـartifact", reason)


class StageTests(unittest.TestCase):
    def setUp(self):
        self.env = os.environ.pop("AV_STAGE", None)

    def tearDown(self):
        os.environ.pop("AV_STAGE", None)
        if self.env is not None:
            os.environ["AV_STAGE"] = self.env

    def test_the_workflow_can_ask_for_prep(self):
        from autovideo.pipeline import build
        os.environ["AV_STAGE"] = "prep"
        self.assertEqual(build.stage(), "prep")

    def test_script_and_full_are_unchanged(self):
        from autovideo.pipeline import build
        os.environ["AV_STAGE"] = "script"
        self.assertEqual(build.stage(), "script")
        os.environ["AV_STAGE"] = "video"
        self.assertEqual(build.stage(), "full")
        os.environ.pop("AV_STAGE", None)
        self.assertEqual(build.stage(), "full")


class PublishGuardTests(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)
        with open(os.path.join(self.base, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"job": _job()}, f)

    def _rec(self):
        return {"slot": "video", "publish_at": PUBLISH_AT, "revision": 1,
                "run_id": "555", "status": "ready", "problems": []}

    def test_an_unfinished_job_is_refused_before_any_upload(self):
        with open(os.path.join(self.base, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"job": _job(final=False)}, f)
        with mock.patch("autovideo.pipeline.build._upload_all") as upload:
            with self.assertRaises(prep.Refused):
                prep.publish_prepared(self._rec(), self.video, base=self.base,
                                      log=lambda *a: None)
        self.assertFalse(upload.called)

    def test_a_job_already_on_youtube_is_refused(self):
        with open(os.path.join(self.base, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"job": _job(video_id="yt-old")}, f)
        with mock.patch("autovideo.pipeline.build._upload_all") as upload:
            with self.assertRaises(prep.Refused):
                prep.publish_prepared(self._rec(), self.video, base=self.base,
                                      log=lambda *a: None)
        self.assertFalse(upload.called)

    def test_an_already_published_slot_is_refused(self):
        # «اتنشر» معناها معرّف منصة حقيقي، مش مجرد علامة.
        from autovideo import history
        job = _job()
        st = {"job": job}
        with open(os.path.join(self.base, "state.json"), "w", encoding="utf-8") as f:
            json.dump(st, f)
        rec = dict(self._rec())
        rec["published"] = {"at": "2026-12-28T08:31:00+0200", "video_id": "yt1"}
        with mock.patch.object(history, "published_today", return_value=True), \
                mock.patch("autovideo.pipeline.build._upload_all") as upload:
            with self.assertRaises(prep.Refused):
                prep.publish_prepared(rec, self.video, base=self.base,
                                      log=lambda *a: None)
        self.assertFalse(upload.called)

    def test_a_publish_stamp_with_no_platform_id_does_not_block(self):
        # ٢٧ ديسمبر: سجل published بمعرّفات فاضية (الوظيفة عدّت من غير رفع).
        # ده مش نشر، والموعد لازم يرجع قابل للنشر بدل ما اليوم يضيع.
        from autovideo import history
        with open(os.path.join(self.base, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"job": _job()}, f)
        rec = dict(self._rec())
        rec["published"] = {"at": "2026-12-28T08:31:00+0200"}
        with mock.patch.object(history, "published_today", return_value=True), \
                mock.patch("autovideo.pipeline.build._upload_all") as upload:
            with self.assertRaises(prep.Refused) as ctx:
                prep.publish_prepared(rec, self.video, base=self.base,
                                      log=lambda *a: None)
        # اتخطى حارس «اتنشر النهاردة» ووصل للرفع فعلًا؛ الرفض اللي بعده
        # سببه إن الموك مابيرجّعش معرّف منصة، مش إن الموعد متقفل.
        self.assertTrue(upload.called)
        self.assertIn("مفيش أي منصة", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()


class UncheckedStatusTests(unittest.TestCase):
    """فحص الحقائق المتخطي = unchecked مش failed، والبوابة تفضل قافلة.

    تشغيل 143: الفيديو اتبنى كامل (14.8MB) والسجل قال failed بسبب
    «فحص الحقائق اتخطى: True». الحالة الجديدة بتقول الحقيقة، والبوابة لسه
    مابتقبلش غير ready.
    """

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def test_status_for(self):
        self.assertEqual(prep.status_for([]), "ready")
        self.assertEqual(prep.status_for(["فحص الحقائق اتخطى: x"]), "unchecked")
        self.assertEqual(prep.status_for(["فحص الحقائق اتخطى: x", "مشاهد بصوت بديل: 2"]),
                         "failed")
        self.assertEqual(prep.status_for(["ملف الفيديو مش موجود"]), "failed")

    def test_record_is_unchecked_not_failed(self):
        rec = prep.build_record("video", PUBLISH_AT, job=_job(fact_check_skipped=True),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        self.assertEqual(rec["status"], "unchecked")
        self.assertTrue(any("الحقائق" in p for p in rec["problems"]))

    def test_record_carries_the_drive_error(self):
        rec = prep.build_record("video", PUBLISH_AT,
                                job=_job(drive_error="HttpError 403: insufficient scope"),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        self.assertEqual(rec["drive_error"], "HttpError 403: insufficient scope")
        self.assertEqual(rec["drive_link"], "")

    def test_gate_refuses_an_unchecked_record(self):
        rec = prep.build_record("video", PUBLISH_AT, job=_job(fact_check_skipped="quota"),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertTrue(reason)


class RetryFactCheckTests(unittest.TestCase):
    """محاولة واحدة بس: لو الكوتة رجعت الفحص يعدي، ولو لسه خلصانة مفيش انتظار."""

    def test_one_pass_clears_the_flag(self):
        job = _job(fact_check_skipped="all models are out of quota")
        with mock.patch("autovideo.script.factcheck.fact_check2",
                        lambda data, gemini, cfg=None: data.clear()):
            self.assertTrue(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertNotIn("fact_check_skipped", job)

    def test_still_skipped_keeps_the_flag_and_returns_false(self):
        job = _job(fact_check_skipped="all models are out of quota")

        def fake(data, gemini, cfg=None):
            data["fact_check_skipped"] = "FACTCHECK SKIPPED: quota"

        with mock.patch("autovideo.script.factcheck.fact_check2", fake):
            self.assertFalse(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertIn("fact_check_skipped", job)

    def test_exception_never_raises(self):
        job = _job(fact_check_skipped="quota")

        def boom(data, gemini, cfg=None):
            raise RuntimeError("quota exhausted")

        with mock.patch("autovideo.script.factcheck.fact_check2", boom):
            self.assertFalse(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertIn("fact_check_skipped", job)

    def test_no_flag_means_no_call(self):
        called = []
        with mock.patch("autovideo.script.factcheck.fact_check2",
                        lambda *a, **k: called.append(1)):
            self.assertFalse(prep.retry_fact_check(_job(), log=lambda *a: None))
        self.assertEqual(called, [])


class DriveErrorSourceTests(unittest.TestCase):
    """سبب فشل رفع درايف لازم يتسجل على المهمة، مش يطبع في اللوج بس."""

    def test_build_stores_the_reason_on_the_job(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "autovideo", "pipeline", "build.py")
        src = open(path, encoding="utf-8").read()
        idx = src.find('print("DRIVE upload failed:')
        self.assertGreater(idx, 0, "خطوة رفع درايف مش موجودة")
        window = src[max(0, idx - 400):idx]
        self.assertIn('job["drive_error"]', window,
                      "سبب فشل الرفع لازم يتكتب في job قبل الطباعة")


class GateMessageTests(unittest.TestCase):
    """رسالة البوابة لازم تفرّق بين «النص مااتدققش» و«فشل»."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def _write(self, job):
        rec = prep.build_record("video", PUBLISH_AT, job=job, video_path=self.video,
                                base=self.base, log=lambda *a: None)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        return rec

    def test_unchecked_says_the_text_was_not_checked(self):
        self._write(_job(fact_check_skipped="all models are out of quota"))
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertIn("مااتدققش", reason)
        self.assertNotIn("فشل", reason)

    def test_other_problems_still_say_failed(self):
        self._write(_job(final=False))
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertIn("فشل", reason)


class UncheckedStatusTests(unittest.TestCase):
    """فحص الحقائق المتخطي = unchecked مش failed، والبوابة تفضل قافلة.

    تشغيل 143: الفيديو اتبنى كامل (14.8MB) والسجل قال failed بسبب
    «فحص الحقائق اتخطى: True». الحالة الجديدة بتقول الحقيقة، والبوابة لسه
    مابتقبلش غير ready.
    """

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def test_status_for(self):
        self.assertEqual(prep.status_for([]), "ready")
        self.assertEqual(prep.status_for(["فحص الحقائق اتخطى: x"]), "unchecked")
        self.assertEqual(prep.status_for(["فحص الحقائق اتخطى: x", "مشاهد بصوت بديل: 2"]),
                         "failed")
        self.assertEqual(prep.status_for(["ملف الفيديو مش موجود"]), "failed")

    def test_record_is_unchecked_not_failed(self):
        rec = prep.build_record("video", PUBLISH_AT, job=_job(fact_check_skipped=True),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        self.assertEqual(rec["status"], "unchecked")
        self.assertTrue(any("الحقائق" in p for p in rec["problems"]))

    def test_record_carries_the_drive_error(self):
        rec = prep.build_record("video", PUBLISH_AT,
                                job=_job(drive_error="HttpError 403: insufficient scope"),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        self.assertEqual(rec["drive_error"], "HttpError 403: insufficient scope")
        self.assertEqual(rec["drive_link"], "")

    def test_gate_refuses_an_unchecked_record(self):
        rec = prep.build_record("video", PUBLISH_AT, job=_job(fact_check_skipped="quota"),
                                video_path=self.video, base=self.base, log=lambda *a: None)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertTrue(reason)


class RetryFactCheckTests(unittest.TestCase):
    """محاولة واحدة بس: لو الكوتة رجعت الفحص يعدي، ولو لسه خلصانة مفيش انتظار."""

    def test_one_pass_clears_the_flag(self):
        job = _job(fact_check_skipped="all models are out of quota")
        with mock.patch("autovideo.script.factcheck.fact_check2",
                        lambda data, gemini, cfg=None: data.clear()):
            self.assertTrue(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertNotIn("fact_check_skipped", job)

    def test_still_skipped_keeps_the_flag_and_returns_false(self):
        job = _job(fact_check_skipped="all models are out of quota")

        def fake(data, gemini, cfg=None):
            data["fact_check_skipped"] = "FACTCHECK SKIPPED: quota"

        with mock.patch("autovideo.script.factcheck.fact_check2", fake):
            self.assertFalse(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertIn("fact_check_skipped", job)

    def test_exception_never_raises(self):
        job = _job(fact_check_skipped="quota")

        def boom(data, gemini, cfg=None):
            raise RuntimeError("quota exhausted")

        with mock.patch("autovideo.script.factcheck.fact_check2", boom):
            self.assertFalse(prep.retry_fact_check(job, log=lambda *a: None))
        self.assertIn("fact_check_skipped", job)

    def test_no_flag_means_no_call(self):
        called = []
        with mock.patch("autovideo.script.factcheck.fact_check2",
                        lambda *a, **k: called.append(1)):
            self.assertFalse(prep.retry_fact_check(_job(), log=lambda *a: None))
        self.assertEqual(called, [])


class DriveErrorSourceTests(unittest.TestCase):
    """سبب فشل رفع درايف لازم يتسجل على المهمة، مش يطبع في اللوج بس."""

    def test_build_stores_the_reason_on_the_job(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "autovideo", "pipeline", "build.py")
        src = open(path, encoding="utf-8").read()
        idx = src.find('print("DRIVE upload failed:')
        self.assertGreater(idx, 0, "خطوة رفع درايف مش موجودة")
        window = src[max(0, idx - 400):idx]
        self.assertIn('job["drive_error"]', window,
                      "سبب فشل الرفع لازم يتكتب في job قبل الطباعة")


class GateMessageTests(unittest.TestCase):
    """رسالة البوابة لازم تفرّق بين «النص مااتدققش» و«فشل»."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.video = os.path.join(self.base, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * prep.MIN_BYTES)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def _write(self, job):
        rec = prep.build_record("video", PUBLISH_AT, job=job, video_path=self.video,
                                base=self.base, log=lambda *a: None)
        prep.write_record(rec, base=self.base, log=lambda *a: None)
        return rec

    def test_unchecked_says_the_text_was_not_checked(self):
        self._write(_job(fact_check_skipped="all models are out of quota"))
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertIn("مااتدققش", reason)
        self.assertNotIn("فشل", reason)

    def test_other_problems_still_say_failed(self):
        self._write(_job(final=False))
        ok, reason, _rec = prep.gate("video", PUBLISH_AT, base=self.base)
        self.assertFalse(ok)
        self.assertIn("فشل", reason)


if __name__ == "__main__":
    unittest.main()
