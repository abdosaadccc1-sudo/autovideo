#!/usr/bin/env python3
"""صوت المشهد لازم يكون فيه كلام فعلي، مش ملف بطول سليم ونص ساكت.

التشغيل #43 وصل للدمج بمشهد صوته ساكت، والفحص مسكه بعد ١٠٥ ثانية دمج.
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
from autovideo.media import audio

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _mp3(path, secs, silent=True):
    src = "anullsrc=r=44100:cl=stereo" if silent else "sine=frequency=300:sample_rate=44100"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", src, "-t", "%.2f" % secs, path], check=True)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class SilentMp3Tests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self._orig = audio.make_audio_edge
        self.calls = []

    def tearDown(self):
        audio.make_audio_edge = self._orig
        shutil.rmtree(self.work, ignore_errors=True)

    def _edge(self, silent_first, silent_second=True):
        def fake(i, scene, work=None, voice=None, cfg=None, **kw):
            self.calls.append(voice)
            path = os.path.join(self.work, "%d.mp3" % i)
            first = len(self.calls) == 1
            _mp3(path, 3.0, silent=(silent_first if first else silent_second))
            return path
        audio.make_audio_edge = fake

    def test_a_good_mp3_is_left_alone(self):
        self._edge(silent_first=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            path = audio.make_audio(0, {"narration": "نص"}, self.work,
                                    cfg={"tts_provider": "edge"})
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len(self.calls), 1, "مفيش إعادة توليد لصوت سليم")
        self.assertNotIn("TTS SILENT", buf.getvalue())

    def test_a_silent_first_result_recovers_on_the_same_voice_retry(self):
        # أول ملف ساكت، والتاني بنفس الصوت سليم
        self._edge(silent_first=True, silent_second=False)
        scene = {"narration": "نص"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            path = audio.make_audio(0, scene, self.work, cfg={"tts_provider": "edge"})
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len(self.calls), 2)
        self.assertIsNone(self.calls[1], "إعادة بنفس الصوت، مش بصوت تاني")
        self.assertNotIn("voice_fallback", scene, "صوت واحد، مفيش اختلاط")
        out = buf.getvalue()
        self.assertIn("retrying the same voice", out)
        self.assertIn("recovered with", out)
        self.assertNotIn("MIXED VOICE", out)

    def test_the_text_probe_is_logged_with_the_failure(self):
        self._edge(silent_first=True, silent_second=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            audio.make_audio(0, {"narration": "١٩٩٠ كانت سنة مهمة"}, self.work,
                             cfg={"tts_provider": "edge"})
        out = buf.getvalue()
        self.assertIn("chars, first word", out)
        self.assertIn("starts with a digit", out)

    def test_the_fallback_voice_only_runs_after_the_same_voice_gives_up(self):
        calls = []

        def fake(i, scene, work=None, voice=None, cfg=None, **kw):
            calls.append(voice)
            path = os.path.join(self.work, "%d.mp3" % i)
            # نفس الصوت: ساكت دايمًا. البديل: سليم.
            silent = voice != audio.VOICE_FALLBACK
            _mp3(path, 3.0, silent=silent)
            return path
        audio.make_audio_edge = fake
        scene = {"narration": "نص"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            audio.make_audio(0, scene, self.work, cfg={"tts_provider": "edge"})
        self.assertEqual(len(calls), audio.SILENT_RETRIES + 2,
                         "محاولة + إعادتين بنفس الصوت + محاولة بالبديل")
        self.assertEqual(calls[-1], audio.VOICE_FALLBACK)
        self.assertTrue(scene.get("voice_fallback"), "المشهد متعلّم إن صوته بديل")
        out = buf.getvalue()
        self.assertIn("MIXED VOICE: scene 1 narrated by %s" % audio.VOICE_FALLBACK, out)

    def test_every_voice_failing_still_raises(self):
        self._edge(silent_first=True, silent_second=True)
        with self.assertRaises(PermanentError) as ctx:
            audio.make_audio(0, {"narration": "نص"}, self.work,
                             cfg={"tts_provider": "edge"})
        msg = str(ctx.exception)
        self.assertIn("صوت المشهد 1 ساكت", msg)
        self.assertIn(audio.VOICE_FALLBACK, msg)
        self.assertIn("dB", msg)

    def test_the_scene_number_is_the_one_that_failed(self):
        self._edge(silent_first=True, silent_second=True)
        with self.assertRaises(PermanentError) as ctx:
            audio.make_audio(6, {"narration": "نص"}, self.work,
                             cfg={"tts_provider": "edge"})
        self.assertIn("صوت المشهد 7 ساكت", str(ctx.exception))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class NarrationWindowTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        for i in range(3):
            _mp3(os.path.join(self.work, "%d.mp3" % i), 5.0, silent=False)
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                            "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100",
                            "-t", "5.4", os.path.join(self.work, "%d.mp4" % i)],
                           check=True)
        self.path = os.path.join(self.work, "narration.m4a")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100",
                        "-t", "15.4", self.path], check=True)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def _run(self, job):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bad = audio.silent_scenes(self.path, job, self.work)
        return bad, buf.getvalue()

    def test_every_scene_prints_its_window_and_level(self):
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        bad, out = self._run(job)
        self.assertEqual(bad, [])
        self.assertIn("NARR scene 1: window 0.5-4.7s, mean", out)
        self.assertIn("NARR scene 2: window 5.2-9.6s, mean", out)
        self.assertIn("NARR scene 3: window 10.1-14.3s, mean", out)

    def test_the_first_scene_starts_after_the_intro_fade(self):
        job = {"scenes": [{}, {}], "scene_starts": [0.0, 4.9]}
        _bad, out = self._run(job)
        self.assertIn("NARR scene 1: window 0.5-", out, "بعد fade المقدمة")

    def test_the_last_scene_stops_before_the_outro_fade(self):
        job = {"scenes": [{}, {}], "scene_starts": [0.0, 4.9]}
        _bad, out = self._run(job)
        self.assertIn("NARR scene 2: window 5.2-9.4s", out, "قبل fade الخاتمة")

    def _narr(self, secs, silent=False):
        src = ("anullsrc=r=44100:cl=stereo" if silent
               else "sine=frequency=300:sample_rate=44100")
        path = os.path.join(self.work, "narration.m4a")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", src, "-t", "%.2f" % secs, path], check=True)
        return path

    @staticmethod
    def _scene_line(out, n):
        return [x for x in out.splitlines() if x.startswith("NARR scene %d" % n)][0]

    def test_the_file_duration_is_logged_next_to_the_windows(self):
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        _bad, out = self._run(job)
        self.assertIn("NARR file: ", out)
        self.assertIn("narration.m4a", out)

    def test_a_window_past_the_end_is_clamped_and_measured(self):
        # التعليق 12 ثانية والمشهد الأخير بيدخل لحد 14.3: النافذة بتتقص عند 12
        path = self._narr(12.0)
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bad = audio.silent_scenes(path, job, self.work)
        out = buf.getvalue()
        self.assertEqual(bad, [], "النافذة اتقاست وطلعت سليمة")
        line = self._scene_line(out, 3)
        self.assertIn("mean", line)
        self.assertNotIn("skipped", line)

    def test_an_unmeasurable_window_warns_and_does_not_fail(self):
        # التعليق 10 ثواني، والمشهد الأخير بيبدأ عند 10.1: مفيش حاجة تتقاس
        path = self._narr(10.0)
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bad = audio.silent_scenes(path, job, self.work)
        out = buf.getvalue()
        self.assertEqual(bad, [], "المشهد اللي مقدرناش نقيسه مش دليل على صوت ضايع")
        line = self._scene_line(out, 3)
        self.assertIn("inconclusive", line)
        self.assertIn("skipped", line)

    def test_a_clamped_window_that_is_measured_and_silent_still_fails(self):
        path = self._narr(12.0, silent=True)
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bad = audio.silent_scenes(path, job, self.work)
        out = buf.getvalue()
        self.assertIn(2, bad, "النافذة اللي اتقصّت واتقاست ساكتة لازم توقف البناء")
        line = self._scene_line(out, 3)
        self.assertIn("mean", line)
        self.assertNotIn("skipped", line)

    def test_a_silent_window_is_flagged(self):
        silent = os.path.join(self.work, "quiet.m4a")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "anullsrc=r=44100:cl=stereo", "-t", "15.4", silent],
                       check=True)
        job = {"scenes": [{}, {}, {}], "scene_starts": [0.0, 4.9, 9.8]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bad = audio.silent_scenes(silent, job, self.work)
        self.assertEqual(bad, [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
