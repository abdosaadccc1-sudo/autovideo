#!/usr/bin/env python3
"""فرض الطول: قياس الصوت الحقيقي ومحاولة توسيع واحدة.

الاختبارات بتعمل ملفات mp3 حقيقية بأطوال معروفة، والنداء لـ Gemini بديل، عشان
نتأكد إن القرار بيتاخد من المدد الفعلية مش من تقدير.
"""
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


class FitTargetTests(unittest.TestCase):
    """هدف الطول بيتحسب من الكلام اللي فضل بعد التدقيق."""

    def _scenes(self, words=10, n=3):
        return [{"narration": " ".join(["كلمة"] * words)} for _ in range(n)]

    def test_no_shrink_keeps_the_requested_target(self):
        # 30 كلمة بسرعة 100 = 18 ثانية تعليق + هوامش المشاهد
        self.assertEqual(length.fit_target(self._scenes(), 20, {}, shrink=0.0), 20)

    def test_achievable_is_words_plus_scene_overheads(self):
        ach = length.achievable_secs(self._scenes(), {})
        self.assertAlmostEqual(ach, 18.0 + 1.2 + 2.0 + 2.5 - 1.5, delta=0.6)

    def test_shrink_rebuilds_the_target_down(self):
        got = length.fit_target(self._scenes(), 24, {}, shrink=0.25)
        self.assertLess(got, 24)
        self.assertGreater(got, 20)

    def test_shrink_that_cannot_fill_the_target_fails(self):
        with self.assertRaises(PermanentError):
            length.fit_target(self._scenes(), 60, {}, shrink=0.25)

    def test_min_fill_is_configurable(self):
        with self.assertRaises(PermanentError):
            length.fit_target(self._scenes(), 30, {"fact_check_min_fill": 0.95}, shrink=0.25)
        got = length.fit_target(self._scenes(), 30, {"fact_check_min_fill": 0.6}, shrink=0.25)
        self.assertLess(got, 30, "بيتبني هدف أقصر بدل ما البناء يقف")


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


if __name__ == "__main__":
    unittest.main()
