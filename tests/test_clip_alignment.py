#!/usr/bin/env python3
"""مقطع المشهد لازم يطابق صوته قبل الدمج.

التشغيل #42 وصل للدمج بمشهدين من غير صوت (المقطع اتعمل قبل ما الصوت يتعاد
توليده بعد التوسيع)، والفحص القديم مسكها بعد ٢١٠ ثانية دمج.
"""
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import time
import unittest

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.pipeline import build, length

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _mp3(path, secs):
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "anullsrc=r=44100:cl=stereo", "-t", "%.2f" % secs, path],
                   check=True)


def _mp4(path, secs, audio=None, size="64x64"):
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
           "-i", "color=c=black:s=%s:r=10" % size]
    if audio:
        cmd += ["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac"]
    cmd += ["-t", "%.2f" % secs, path]
    subprocess.run(cmd, check=True)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RefreshStaleClipsTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        _mp3(os.path.join(self.work, "0.mp3"), 5.0)
        _mp3(os.path.join(self.work, "1.mp3"), 5.0)
        _mp4(os.path.join(self.work, "0.mp4"), 5.4, os.path.join(self.work, "0.mp3"))
        _mp4(os.path.join(self.work, "1.mp4"), 5.4, os.path.join(self.work, "1.mp3"))
        self.job = {"scenes": [{"clip": True}, {"clip": True}]}

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_a_fresh_clip_is_left_alone(self):
        self.assertEqual(build._refresh_stale_clips(self.job, self.work), 0)
        self.assertTrue(self.job["scenes"][0]["clip"])

    def test_a_clip_older_than_its_audio_is_rebuilt(self):
        mp4 = os.path.join(self.work, "0.mp4")
        os.utime(mp4, (time.time() - 60, time.time() - 60))
        with contextlib.redirect_stdout(io.StringIO()):
            fixed = build._refresh_stale_clips(self.job, self.work)
        self.assertEqual(fixed, 1)
        self.assertFalse(self.job["scenes"][0]["clip"], "هيتعاد بناؤه من الصوت الحالي")
        self.assertTrue(self.job["scenes"][1]["clip"])

    def test_a_clip_shorter_than_its_audio_is_rebuilt(self):
        # الصوت بقى أطول بعد إعادة التوليد، والمقطع فضل على الطول القديم
        _mp3(os.path.join(self.work, "1.mp3"), 9.0)
        with contextlib.redirect_stdout(io.StringIO()):
            fixed = build._refresh_stale_clips(self.job, self.work)
        self.assertEqual(fixed, 1)
        self.assertFalse(self.job["scenes"][1]["clip"])


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AssertClipsTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        _mp3(os.path.join(self.work, "0.mp3"), 5.0)
        _mp3(os.path.join(self.work, "1.mp3"), 5.0)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_a_good_clip_passes(self):
        _mp4(os.path.join(self.work, "0.mp4"), 5.4, os.path.join(self.work, "0.mp3"))
        _mp4(os.path.join(self.work, "1.mp4"), 5.4, os.path.join(self.work, "1.mp3"))
        build._assert_clips({"scenes": [{}, {}]}, self.work)

    def test_a_clip_without_audio_fails_naming_the_scene(self):
        _mp4(os.path.join(self.work, "0.mp4"), 5.4, os.path.join(self.work, "0.mp3"))
        _mp4(os.path.join(self.work, "1.mp4"), 5.4)          # من غير صوت
        with self.assertRaises(PermanentError) as ctx:
            build._assert_clips({"scenes": [{}, {}]}, self.work)
        self.assertIn("2", str(ctx.exception))
        self.assertIn("من غير مسار صوت", str(ctx.exception))

    def test_a_clip_shorter_than_its_audio_fails(self):
        _mp4(os.path.join(self.work, "0.mp4"), 2.0, os.path.join(self.work, "0.mp3"))
        _mp4(os.path.join(self.work, "1.mp4"), 5.4, os.path.join(self.work, "1.mp3"))
        with self.assertRaises(PermanentError) as ctx:
            build._assert_clips({"scenes": [{}, {}]}, self.work)
        self.assertIn("أقصر من صوته", str(ctx.exception))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ModelLineTests(unittest.TestCase):
    def test_the_model_line_counts_the_spoken_text_after_expansion(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2):
                _mp3(os.path.join(d, "%d.mp3" % i), 7.5)
            job = {"scenes": [{"narration": "كلمة " * 15, "tts": "كَلِمَة " * 15}
                              for _ in range(2)]}
            before = io.StringIO()
            with contextlib.redirect_stdout(before):
                length.measured_target(job, d, 60.0, {})
            # التوسيع بيطوّل النص بعد الصوت: السطر لازم يعدّ النص الجديد
            for sc in job["scenes"]:
                sc["narration"] = sc["narration"] * 2
                sc["tts"] = sc["tts"] * 2
            after = io.StringIO()
            with contextlib.redirect_stdout(after):
                length.measured_target(job, d, 60.0, {})
            self.assertIn("240 chars", before.getvalue())
            self.assertIn("480 chars", after.getvalue())

@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ReuseMediaLengthTests(unittest.TestCase):
    """الميديا البديلة لازم تغطي صوت المشهد، مش طول المشهد المانح.

    التشغيل #108: مشهد من غير صورة (مزود الصور خلص) خد ميديا مشهد 9.64s وصوته
    هو 11.06s، و-shortest قص المقطع على طول المانح، فوقف البناء عند فحص
    المقاطع قبل الدمج بدل ما يعمل فيديو من غير تعليق.
    """

    AUDIO = 11.06
    DONOR = 9.64

    def setUp(self):
        self.work = tempfile.mkdtemp()
        _mp3(os.path.join(self.work, "0.mp3"), self.DONOR)
        _mp3(os.path.join(self.work, "1.mp3"), self.AUDIO)
        _mp4(os.path.join(self.work, "0.mp4"), self.DONOR,
             os.path.join(self.work, "0.mp3"), size="320x180")

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_the_reused_clip_covers_the_scene_audio(self):
        job = {"scenes": [{"clip": True}, {}]}
        with contextlib.redirect_stdout(io.StringIO()):
            reused = build._reuse_missing_media(job, self.work,
                                                {"video_res": "160x90"})
        self.assertEqual(reused, 1)
        clip = os.path.join(self.work, "1.mp4")
        self.assertTrue(os.path.exists(clip))
        d = build.media_video.duration_or_zero(clip)
        self.assertGreaterEqual(
            d + 0.05, self.AUDIO,
            "المقطع المعاد استخدامه %.2fs وصوت مشهده %.2fs" % (d, self.AUDIO))
        self.assertLessEqual(
            d, self.AUDIO + 0.6,
            "المقطع أطول من صوته بكتير: %.2fs لصوت %.2fs" % (d, self.AUDIO))
        with contextlib.redirect_stdout(io.StringIO()):
            build._assert_clips(job, self.work)


if __name__ == "__main__":
    unittest.main()
