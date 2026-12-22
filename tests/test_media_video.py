#!/usr/bin/env python3
"""media/video.py و media/audio.py بأوامر ffmpeg حقيقية على ملفات صغيرة.

الاختبار بيتخطى نفسه لو ffmpeg مش متسطّب، عشان مايفشلش على جهاز ناقص أدوات.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import config
from autovideo.media import audio as A
from autovideo.media import video as V

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

CFG = {"video_res": "640x360", "subs": False, "music": False, "sfx": False,
       "loudnorm": True, "strict_review": True}


class DurationTests(unittest.TestCase):
    def test_video_size_from_config(self):
        self.assertEqual(V.video_size({"video_res": "1920x1080"}), (1920, 1080))
        self.assertEqual(V.video_size({"video_res": "bad"}), (1280, 720))
        self.assertEqual(V.video_size({}), (1280, 720))

    def test_duration_or_zero_on_missing_file(self):
        self.assertEqual(V.duration_or_zero("/nonexistent.mp4"), 0.0)

    def test_sub_filter_is_empty_without_vtt(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(V.sub_filter(0, work=d, cfg={"subs": True}), "")


class FfmpegErrorTests(unittest.TestCase):
    """فشل ffmpeg لازم يوصل برسالة فيها آخر stderr، مش بس الأمر."""

    def test_failure_message_keeps_stderr_tail(self):
        real = V.subprocess.run

        def boom(cmd, *a, **k):
            raise subprocess.CalledProcessError(234, cmd, "", "X" * 2000 + "TAILMARK")

        V.subprocess.run = boom
        try:
            with self.assertRaises(RuntimeError) as cm:
                V._run_ffmpeg(["ffmpeg", "-i", "a.mp4"], "concat (13 parts)")
        finally:
            V.subprocess.run = real
        msg = str(cm.exception)
        self.assertIn("TAILMARK", msg)
        self.assertIn("concat (13 parts)", msg)
        self.assertLess(len(msg), 900)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RealRenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        # جذر المشروع بيتحوّل للمجلد المؤقت: وإلا intro.mp4 و outro.mp4
        # اللي في الريبو بيتدمجوا مع المشاهد وبيبقى طول الفيديو الضعف.
        self._orig_base = config.BASE
        config.BASE = self.work
        for i in (0, 1):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc2=s=640x360", "-frames:v", "1",
                            os.path.join(self.work, "%d.jpg" % i)], check=True)
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=220:duration=3", "-c:a", "libmp3lame",
                            os.path.join(self.work, "%d.mp3" % i)], check=True)

    def tearDown(self):
        config.BASE = self._orig_base
        self.tmp.cleanup()

    def test_clip_matches_its_audio(self):
        clip = V.make_clip(0, work=self.work, cfg=CFG)
        self.assertTrue(os.path.exists(clip))
        self.assertAlmostEqual(V.duration(clip), 3.4, delta=0.3)
        self.assertEqual(V.review_scene(0, self.work), [])
        self.assertTrue(A.has_audio(clip))
        self.assertTrue(A.voice_ok(os.path.join(self.work, "0.mp3")))

    def test_concat_two_scenes_with_crossfade(self):
        job = {"scenes": [{"narration": "a"}, {"narration": "b"}]}
        for i in (0, 1):
            V.make_clip(i, work=self.work, cfg=CFG)
        final = V.concat(job, work=self.work, cfg=CFG)
        # 3.4 + 3.4 - 0.5 crossfade
        self.assertAlmostEqual(V.duration(final), 6.3, delta=0.4)
        self.assertEqual(A.silent_scenes(final, job, self.work), [])
        V.check_video(final, job, self.work)

    def test_concat_repairs_part_without_audio(self):
        job = {"scenes": [{"narration": "a"}, {"narration": "b"}]}
        for i in (0, 1):
            V.make_clip(i, work=self.work, cfg=CFG)
        p0 = os.path.join(self.work, "0.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-i", p0, "-an", "-c", "copy", p0 + ".mute.mp4"], check=True)
        os.replace(p0 + ".mute.mp4", p0)
        self.assertFalse(A.has_audio(p0))
        final = V.concat_parts(job, work=self.work, cfg=CFG)
        self.assertTrue(A.has_audio(final))
        self.assertTrue(os.path.exists(os.path.join(self.work, "_audiofix_0.mp4")))
        self.assertAlmostEqual(V.duration(final), 6.3, delta=0.5)

    def test_concat_names_part_without_video(self):
        job = {"scenes": [{"narration": "a"}, {"narration": "b"}]}
        for i in (0, 1):
            V.make_clip(i, work=self.work, cfg=CFG)
        p0 = os.path.join(self.work, "0.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-i", os.path.join(self.work, "0.mp3"),
                        "-c:a", "aac", p0], check=True)
        with self.assertRaises(RuntimeError) as cm:
            V.concat_parts(job, work=self.work, cfg=CFG)
        self.assertIn("0.mp4", str(cm.exception))
        self.assertIn("no video stream", str(cm.exception))

    def test_review_flags_audio_less_clip_even_when_probe_fails(self):
        V.make_clip(0, work=self.work, cfg=CFG)
        p0 = os.path.join(self.work, "0.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-i", p0, "-an", "-c", "copy", p0 + ".mute.mp4"], check=True)
        os.replace(p0 + ".mute.mp4", p0)
        real = subprocess.run

        def probe_boom(cmd, *a, **k):
            if any("blackdetect" in str(x) for x in cmd):
                raise subprocess.TimeoutExpired(cmd, 1)
            return real(cmd, *a, **k)

        V.subprocess.run = probe_boom
        try:
            probs = V.review_scene(0, self.work)
        finally:
            V.subprocess.run = real
        self.assertIn("مفيش صوت", probs)

    def test_missing_media_raises(self):
        with self.assertRaises(FileNotFoundError):
            V.make_clip(9, work=self.work, cfg=CFG)


if __name__ == "__main__":
    unittest.main(verbosity=2)
