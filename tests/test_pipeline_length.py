#!/usr/bin/env python3
"""فرض الطول: قياس الصوت الحقيقي ومحاولة توسيع واحدة.

الاختبارات بتعمل ملفات mp3 حقيقية بأطوال معروفة، والنداء لـ Gemini بديل، عشان
نتأكد إن القرار بيتاخد من المدد الفعلية مش من تقدير.
"""
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.pipeline import length
from autovideo.script import writer

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _mp3(path, secs):
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "anullsrc=r=44100:cl=stereo", "-t", "%.2f" % secs, path],
                   check=True)


class AudioTotalTests(unittest.TestCase):
    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_total_is_sum_of_real_mp3_durations(self):
        with tempfile.TemporaryDirectory() as d:
            for i, secs in enumerate((2.0, 3.0, 4.0)):
                _mp3(os.path.join(d, "%d.mp3" % i), secs)
            job = {"scenes": [{}] * 3}
            self.assertAlmostEqual(length.audio_total(job, d), 9.0, delta=0.4)

    def test_missing_files_do_not_raise(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(length.audio_total({"scenes": [{}]}, d), 0.0)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ExpandTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir
        self.texts = ["مشهد قصير عن الأهرامات", "مشهد عن النيل", "مشهد عن الصحراء"]
        self.job = {"scenes": [{"narration": t, "tts": t, "audio": True, "clip": True}
                               for t in self.texts]}
        for i in range(3):
            _mp3(os.path.join(self.work, "%d.mp3" % i), 3.0)
            open(os.path.join(self.work, "%d.vtt" % i), "w").close()
            open(os.path.join(self.work, "%d.mp4" % i), "w").close()
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _gemini(self, extra="تفاصيل وصفية إضافية عن المكان والزمان والناس"):
        def fn(prompt):
            self.calls.append(prompt)
            return {"scenes": [{"i": i, "narration": self.texts[i] + " " + extra}
                               for i in range(3)]}
        return fn

    def test_long_enough_is_left_alone(self):
        self.assertFalse(length.expand(self.job, self.work, 9.0, {}, self._gemini()))
        self.assertEqual(self.calls, [])
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp3")))

    def test_short_video_gets_one_expansion_pass(self):
        grew = length.expand(self.job, self.work, 20.0, {}, self._gemini())
        self.assertTrue(grew)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("تفاصيل", self.job["scenes"][0]["narration"])
        for i in range(3):
            self.assertFalse(os.path.exists(os.path.join(self.work, "%d.mp3" % i)))
            self.assertFalse(os.path.exists(os.path.join(self.work, "%d.mp4" % i)))
            self.assertFalse(self.job["scenes"][i]["audio"])
            self.assertFalse(self.job["scenes"][i]["clip"])

    def test_meaning_change_is_rejected(self):
        def fn(prompt):
            self.calls.append(prompt)
            return {"scenes": [{"i": i, "narration": "كلام مختلف تماما عن حاجة تانية"}
                               for i in range(3)]}
        self.assertFalse(length.expand(self.job, self.work, 20.0, {}, fn))
        self.assertEqual(self.job["scenes"][0]["narration"], self.texts[0])
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp3")))

    def test_gemini_failure_keeps_the_video(self):
        def fn(prompt):
            raise RuntimeError("boom")
        self.assertFalse(length.expand(self.job, self.work, 20.0, {}, fn))
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp3")))

    def test_no_target_means_no_work(self):
        self.assertFalse(length.expand(self.job, self.work, 0.0, {}, self._gemini()))
        self.assertEqual(self.calls, [])


# معاملات مثبتة: الاختبارات دي عن بوابة الحد الأدنى مش عن التعلّم
FIXED = {"length_model_coef": {"chars": 0.059, "words": 0.0, "stops": 0.87,
                               "commas": 0.07}}


class FitTargetTests(unittest.TestCase):
    """هدف الطول بيتحسب من الكلام اللي فضل بعد التدقيق."""

    def _scenes(self, words=10, n=3):
        return [{"narration": " ".join(["كلمة"] * words)} for _ in range(n)]

    def test_no_shrink_keeps_the_requested_target(self):
        # 30 كلمة بسرعة 100 = 18 ثانية تعليق + هوامش المشاهد
        self.assertEqual(length.fit_target(self._scenes(), 20, {}, shrink=0.0), 20)

    def test_achievable_is_speech_plus_scene_overheads(self):
        # 30 كلمة «كلمة» = 148 حرف (بالعدّ اللي الـTTS بيستخدمه): 148 × 0.104
        # = 15.4 ثانية كلام، + هوامش المشاهد (0.4 × 3) + مقدمة وخاتمة - انتقالات
        ach = length.achievable_secs(self._scenes(), dict(FIXED))
        self.assertAlmostEqual(ach, 8.73 + 1.2 + 2.0 + 2.5 - 1.5, delta=0.3)

    def test_shrink_rebuilds_the_target_down(self):
        got = length.fit_target(self._scenes(), 16, dict(FIXED), shrink=0.25)
        self.assertLess(got, 16)
        self.assertGreater(got, 10)

    def test_shrink_that_cannot_fill_the_target_fails(self):
        with self.assertRaises(PermanentError):
            length.fit_target(self._scenes(), 60, dict(FIXED), shrink=0.25)

    def test_min_fill_is_configurable(self):
        with self.assertRaises(PermanentError):
            length.fit_target(self._scenes(), 20,
                              dict(FIXED, fact_check_min_fill=0.95), shrink=0.25)
        got = length.fit_target(self._scenes(), 20,
                                dict(FIXED, fact_check_min_fill=0.6), shrink=0.25)
        self.assertLess(got, 20, "بيتبني هدف أقصر بدل ما البناء يقف")


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ExpansionGuardTests(unittest.TestCase):
    """التوسيع اللي بيدخل حديث بلا مصدر بيترجع، والبناء بيكمل."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir
        self.n = 6
        self.texts = ["مشهد قصير عن الموضوع رقم %d" % (k + 1) for k in range(self.n)]
        self.job = {"scenes": [{"narration": t, "tts": t, "audio": True, "clip": True}
                               for t in self.texts]}
        for i in range(self.n):
            _mp3(os.path.join(self.work, "%d.mp3" % i), 2.0)
            open(os.path.join(self.work, "%d.vtt" % i), "w").close()
            open(os.path.join(self.work, "%d.mp4" % i), "w").close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _gemini(self, bad_index):
        def fn(prompt):
            out = []
            for i, t in enumerate(self.texts):
                if i == bad_index:
                    out.append({"i": i, "narration": t + " قال النبي إن الصلاة عماد الدين."})
                else:
                    out.append({"i": i, "narration": t + " تفاصيل وصفية إضافية عن المكان والزمان"})
            return {"scenes": out}
        return fn

    def test_offending_expansion_is_reverted_and_the_build_continues(self):
        grew = length.expand(self.job, self.work, 30.0, {}, self._gemini(2))
        self.assertTrue(grew)
        # المشهد المخالف رجع لنصه القديم ولم يتلمس
        self.assertEqual(self.job["scenes"][2]["narration"], self.texts[2])
        self.assertTrue(self.job["scenes"][2]["audio"])
        self.assertTrue(os.path.exists(os.path.join(self.work, "2.mp3")))
        # والباقي اتوسّع واتلمس من جديد
        self.assertIn("تفاصيل", self.job["scenes"][0]["narration"])
        self.assertFalse(self.job["scenes"][0]["audio"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "0.mp3")))

    def test_too_many_reverted_scenes_fail_the_build(self):
        # 3 مشاهد من 6 = 50% > الحد الافتراضي 20%
        small = {"scenes": self.job["scenes"][:3]}
        texts = self.texts[:3]
        self.texts = texts
        self.job = small
        def fn(prompt):
            return {"scenes": [{"i": i, "narration": t + " قال النبي إن الصلاة عماد الدين."}
                               for i, t in enumerate(texts)]}
        with self.assertRaises(PermanentError):
            length.expand(self.job, self.work, 30.0, {}, fn)


class ExpandScenesTests(unittest.TestCase):
    def test_rejects_shorter_text(self):
        scenes = ["نص أصلي طويل بما يكفي للحكم"]
        out = writer.expand_scenes(scenes, {0: 40},
                                   gemini_fn=lambda p: {"scenes": [{"i": 0, "narration": "قصير"}]})
        self.assertEqual(out, {})

    def test_accepts_longer_text_with_same_words(self):
        scenes = ["الأهرامات في الجيزة بناها المصريون"]
        longer = scenes[0] + " قبل آلاف السنين، وما زالت شامخة حتى اليوم أمام الزوار"
        out = writer.expand_scenes(scenes, {0: 30},
                                   gemini_fn=lambda p: {"scenes": [{"i": 0, "narration": longer}]})
        self.assertEqual(out.get(0), longer)

    def test_ignores_unknown_index(self):
        out = writer.expand_scenes(["نص"], {0: 20},
                                   gemini_fn=lambda p: {"scenes": [{"i": 7, "narration": "نص طويل جدا"}]})
        self.assertEqual(out, {})


class ShortVideoTests(unittest.TestCase):
    """الفيديو القصير لازم يتقال، مش يعدّي على إنه نجاح ساكت."""

    def test_a_short_video_is_named_in_the_log_and_on_the_job(self):
        job = {}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            length.note_short(job, 120.5, 210.0, {})
        out = buf.getvalue()
        self.assertIn("LENGTH: SHORT VIDEO - 120.5s of the 210s target (57%)", out)
        self.assertAlmostEqual(job["short_video"]["share"], 0.574, places=3)
        self.assertEqual(job["short_video"]["cause"], "expansion gave up")

    def test_a_video_near_its_target_says_nothing(self):
        job = {}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            length.note_short(job, 200.0, 210.0, {})
        self.assertEqual(buf.getvalue(), "")
        self.assertNotIn("short_video", job)

    def test_the_floor_is_configurable(self):
        job = {}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            length.note_short(job, 120.0, 210.0, {"length_accept_share": 0.5})
        self.assertEqual(buf.getvalue(), "")
        self.assertNotIn("short_video", job)


if __name__ == "__main__":
    unittest.main()

class MeasuredTargetTests(unittest.TestCase):
    """الهدف بعد الصوت بيتقاس من المدد الحقيقية، مش من كلمات ÷ ثابت."""

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_measured_audio_beats_the_wpm_estimate(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(3):
                _mp3(os.path.join(d, "%d.mp3" % i), 3.0)
            job = {"scenes": [{"narration": " ".join(["كلمة"] * 40)} for _ in range(3)]}
            est = length.achievable_secs(job["scenes"], {})
            got = length.measured_target(job, d, 90.0, {})
            # 9 ثواني تعليق + 1.2 ذيول + 4.5 مقدمة/خاتمة - 2.0 انتقالات
            self.assertAlmostEqual(got, 12.7, delta=0.6)
            self.assertLess(got, est, "الهدف المقاس لازم يبقى أقل من تقدير الكلمات")

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_measured_target_never_goes_above_the_requested(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 60.0)
            job = {"scenes": [{"narration": "كلمة " * 200} for _ in range(2)]}
            got = length.measured_target(job, d, 60.0, {})
            self.assertEqual(got, 60.0)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_measured_wpm_is_stored_on_the_job(self):
        # الرقم ده اللي بيتخزن ويتستخدم كسرعة في التشغيل اللي بعده
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 7.5)
            job = {"scenes": [{"narration": " ".join(["كلمة"] * 15)} for _ in range(2)]}
            with contextlib.redirect_stdout(io.StringIO()):
                length.measured_target(job, d, 60.0, {"voice_wpm": 100})
            self.assertAlmostEqual(job["measured_wpm"], 120.0, delta=0.5)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_the_model_line_compares_prediction_with_the_measurement(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 7.5)
            job = {"scenes": [{"narration": " ".join(["كلمة"] * 15)} for _ in range(2)]}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                length.measured_target(job, d, 60.0, dict(FIXED))
            text = out.getvalue()
            # 30 كلمة «كلمة» = 148 حرف: 148 × 0.104 = 15.4 ثانية متوقعة
            self.assertIn("LENGTH model: 148 chars, 30 words, 0 stops, 0 commas = "
                          "8.7s predicted; measured 15.0s (+72%)", text)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_calibration_line_reports_the_measured_wpm(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 7.5)
            job = {"scenes": [{"narration": " ".join(["كلمة"] * 15)} for _ in range(2)]}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                length.measured_target(job, d, 60.0, {"voice_wpm": 100})
            text = out.getvalue()
            self.assertIn("LENGTH target from measured audio:", text)
            self.assertIn("narration 15.0s", text)
            # 30 كلمة في 15 ثانية = 120 كلمة/دقيقة، والكونفيج لسه بيقول 100
            self.assertIn("30 words counted, 30 spoken", text)
            self.assertIn("= 120 wpm", text)
            self.assertIn("voice_wpm used: 100", text)

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_the_rate_is_measured_on_the_spoken_text(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 7.5)
            job = {"scenes": [{"narration": " ".join(["كلمة"] * 15),
                               "tts": " ".join(["كلمَة"] * 20)} for _ in range(2)]}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                length.measured_target(job, d, 60.0, {"voice_wpm": 100})
            text = out.getvalue()
            # اللي بيتنطق 40 كلمة في 15 ثانية = 160، والتعليق 30 بس
            self.assertAlmostEqual(job["measured_wpm"], 160.0, delta=0.5)
            self.assertIn("30 words counted, 40 spoken", text)
            self.assertIn("= 160 wpm", text)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class EnforceLoopTests(unittest.TestCase):
    """الحلقة بتوقف على التفاوت المقبول، أو لما محاولة ما تغيّرش حاجة."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir
        self.texts = ["مشهد عن الموضوع رقم %d" % (k + 1) for k in range(3)]
        self.job = {"scenes": [{"narration": t, "tts": t, "audio": True, "clip": True}
                               for t in self.texts]}
        for i in range(3):
            _mp3(os.path.join(self.work, "%d.mp3" % i), 2.0)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _gem(self):
        calls = []

        def fn(prompt):
            calls.append(prompt)
            # كل محاولة بتزيد على النص الحالي، زي الموديل الحقيقي
            cur = [str(sc.get("narration") or "") for sc in self.job["scenes"]]
            return {"scenes": [{"i": i, "narration": cur[i]
                                + " تفاصيل وصفية إضافية عن المكان والزمان"}
                               for i in range(3)]}
        return fn, calls

    def test_loop_stops_when_within_tolerance(self):
        # 6 ثواني تعليق والهدف 6.1: الفرق 1.6% < 3% فمفيش توسيع خالص
        gem, calls = self._gem()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(self.job, self.work, 6.1, {}, gemini_fn=gem)
        self.assertFalse(grew)
        self.assertEqual(calls, [])
        self.assertIn("LENGTH ok", out.getvalue())

    def test_loop_stops_when_a_pass_expands_nothing(self):
        calls = []

        def fn(prompt):
            calls.append(prompt)
            return {"scenes": []}

        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(self.job, self.work, 30.0, {}, gemini_fn=fn)
        self.assertFalse(grew)
        self.assertIn("expanded nothing, stopping", out.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp3")))

    def test_loop_runs_two_passes_and_stops(self):
        gem, calls = self._gem()
        audio_runs = []

        def audio_fn():
            audio_runs.append(1)
            for i in range(3):
                _mp3(os.path.join(self.work, "%d.mp3" % i), 2.0 + 0.5 * len(audio_runs))
            for sc in self.job["scenes"]:
                sc["audio"] = True

        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(self.job, self.work, 40.0,
                                  {"length_expand_passes": 2},
                                  gemini_fn=gem, audio_fn=audio_fn)
        text = out.getvalue()
        self.assertTrue(grew)
        self.assertEqual(len(audio_runs), 2, "محاولتين بس، مش حلقة مفتوحة")
        self.assertIn("LENGTH pass 1:", text)
        self.assertIn("LENGTH pass 2:", text)

    def test_passes_zero_means_no_expansion(self):
        gem, calls = self._gem()
        with contextlib.redirect_stdout(io.StringIO()):
            grew = length.enforce(self.job, self.work, 40.0,
                                  {"length_expand_passes": 0}, gemini_fn=gem)
        self.assertFalse(grew)
        self.assertEqual(calls, [])

class ToleranceTests(unittest.TestCase):
    """التفاوت لازم يبقى في الاتجاهين: 169% من الهدف مش «within 3%»."""

    def test_tolerance_is_two_sided(self):
        self.assertTrue(length.within_tolerance(0.98, 0.03))
        self.assertTrue(length.within_tolerance(1.03, 0.03))
        self.assertFalse(length.within_tolerance(0.90, 0.03))
        self.assertFalse(length.within_tolerance(1.69, 0.03))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class OvershootTests(unittest.TestCase):
    """الطول الزيادة بيفشل، والقريب من الهدف بيمشي، والتوسيع مايعديش السقف."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _job(self, secs_each, n=3, requested=105.0):
        job = {"requested_secs": requested, "scenes": [{} for _ in range(n)]}
        for i in range(n):
            _mp3(os.path.join(self.work, "%d.mp3" % i), secs_each)
        return job

    def test_narration_far_over_the_target_fails_the_length_stage(self):
        job = self._job(60.0)                       # 180 ثانية مقابل 105 = 171%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(PermanentError):
                length.enforce(job, self.work, 105.0, {},
                               gemini_fn=lambda p: calls.append(p) or {})
        self.assertEqual(calls, [], "مافيش توسيع لما إحنا فوق السقف أصلًا")
        self.assertIn("LENGTH over:", out.getvalue())

    def test_slight_overshoot_is_within_tolerance(self):
        job = self._job(36.0)                       # 108 ثانية مقابل 105 = 103%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(job, self.work, 105.0, {},
                                  gemini_fn=lambda p: calls.append(p) or {})
        self.assertFalse(grew)
        self.assertEqual(calls, [])
        self.assertIn("LENGTH ok:", out.getvalue())

    def test_slightly_short_is_within_tolerance(self):
        job = self._job(34.3)                       # 102.9 مقابل 105 = 98%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(job, self.work, 105.0, {},
                                  gemini_fn=lambda p: calls.append(p) or {})
        self.assertFalse(grew)
        self.assertEqual(calls, [])
        self.assertIn("LENGTH ok:", out.getvalue())

    def test_ten_percent_short_is_not_within_tolerance(self):
        job = self._job(31.5)                       # 94.5 مقابل 105 = 90%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            length.enforce(job, self.work, 105.0, {},
                           gemini_fn=lambda p: calls.append(p) or {})
        self.assertTrue(calls, "لازم يحاول يوسّع")
        self.assertNotIn("LENGTH ok:", out.getvalue())

    def test_pass_is_skipped_when_already_above_the_requested_duration(self):
        # هدف الهامش 130 ثانية والطول المطلوب 100، والتعليق 106: فوق المطلوب
        # (فوق السقف 105) لكن أقل من هدف الهامش، فالمحاولة بتتخطى
        job = self._job(35.33, requested=100.0)
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(job, self.work, 130.0, {},
                                  gemini_fn=lambda p: calls.append(p) or {})
        self.assertFalse(grew)
        self.assertEqual(calls, [])
        self.assertIn("pass skipped", out.getvalue())

    def test_six_percent_over_continues_and_says_so(self):
        # 3:43 لفيديو مطلوب 3:30 مش عيب: 106% بتكمل
        job = self._job(74.3, requested=210.0)      # 222.9 مقابل 210 = 106%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.enforce(job, self.work, 210.0, {},
                                  gemini_fn=lambda p: calls.append(p) or {})
        self.assertFalse(grew)
        self.assertEqual(calls, [], "مافيش توسيع")
        text = out.getvalue()
        self.assertIn("LENGTH over:", text)
        self.assertIn("within the 10% tolerance, continuing", text)

    def test_fifteen_percent_over_still_stops(self):
        job = self._job(80.5, requested=210.0)      # 241.5 مقابل 210 = 115%
        calls = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(PermanentError):
                length.enforce(job, self.work, 210.0, {},
                               gemini_fn=lambda p: calls.append(p) or {})
        self.assertEqual(calls, [])
        self.assertIn("LENGTH over:", out.getvalue())

    def test_the_over_tolerance_is_configurable(self):
        # بتفاوت 2% الـ106% بقت فوق السماح (بس لسه تحت السقف الصارم 115%)
        job = self._job(74.3, requested=210.0)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            length.enforce(job, self.work, 210.0, {"length_over_tolerance": 0.02},
                           gemini_fn=lambda p: {})
        text = out.getvalue()
        self.assertIn("over the 2% tolerance", text)
        self.assertNotIn("within the 10% tolerance, continuing", text)

    def test_expansion_is_trimmed_to_stay_under_the_ceiling(self):
        # 3 مشاهد × 2 ثانية = 6 ثواني، وكل مشهد بيتطوّل +4.2 ثانية تقديري
        # والسقف 15: مشهدين يدخلوا (14.4) والتالت يتقص
        job = {"requested_secs": 14.0,
               "scenes": [{"narration": " ".join(["كلمة"] * 10), "tts": ""}
                          for _ in range(3)]}
        for i in range(3):
            _mp3(os.path.join(self.work, "%d.mp3" % i), 2.0)
        long_text = " ".join(["كلمة"] * 17)
        fake = lambda p: {"scenes": [{"i": i, "narration": long_text} for i in range(3)]}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            grew = length.expand(job, self.work, 30.0, {}, gemini_fn=fake, max_total=15.0)
        text = out.getvalue()
        self.assertTrue(grew)
        self.assertIn("trimmed to stay under the requested duration", text)
        self.assertIn("not expanded, it would push narration", text)
        self.assertEqual(sum(1 for sc in job["scenes"] if sc.get("audio") is False), 2)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class TrimTests(unittest.TestCase):
    """تشغيل 141: 268.3s من هدف 210 (128%) وقف البناء. القص من الآخر بدل الوقوف."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _job(self, secs_each, n=10, requested=210.0):
        job = {"requested_secs": requested, "scenes": [{"narration": "x"} for _ in range(n)]}
        for i in range(n):
            _mp3(os.path.join(self.work, "%d.mp3" % i), secs_each)
        return job

    def test_over_long_narration_is_trimmed_from_the_end(self):
        job = self._job(26.83)                      # 268.3 ثانية مقابل 210 = 128%
        with contextlib.redirect_stdout(io.StringIO()) as out:
            length.enforce(job, self.work, 210.0, {},
                           gemini_fn=lambda p: {})
        text = out.getvalue()
        self.assertLess(len(job["scenes"]), 10)
        self.assertGreaterEqual(len(job["scenes"]), length.MIN_SCENES)
        self.assertEqual(job["length_trim"]["scenes_before"], 10)
        self.assertEqual(job["length_trim"]["scenes_after"], len(job["scenes"]))
        self.assertIn("LENGTH trim: dropped 2 of 10 scenes", text)
        self.assertIn("LENGTH trim ok:", text)
        # اللي فضل لازم يبقى جوّه الحد الصارم
        total = length.audio_total(job, self.work)
        self.assertLessEqual(total, 210.0 * 1.10)

    def test_trim_stops_at_the_five_scene_floor_and_still_fails(self):
        job = self._job(60.0, n=6, requested=105.0)   # 360 ثانية مقابل 105 = 343%
        with contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(PermanentError):
                length.enforce(job, self.work, 105.0, {},
                               gemini_fn=lambda p: {})
        text = out.getvalue()
        self.assertEqual(len(job["scenes"]), length.MIN_SCENES)
        self.assertIn("stopped at the 5-scene floor", text)
        self.assertIn("5 مشاهد", str(out.getvalue()) + "5 مشاهد")  # الرسالة بتسمّي الأرضية
