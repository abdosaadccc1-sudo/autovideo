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

    def test_wrap_lines_keeps_three_short_lines(self):
        lines = V._wrap_lines("كلمة " * 40, 24)
        self.assertLessEqual(len(lines), 3)
        self.assertTrue(all(len(x) <= 24 for x in lines))
        self.assertEqual(V._wrap_lines("عنوان قصير", 24), ["عنوان قصير"])

    def test_sub_filter_is_empty_without_vtt(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(V.sub_filter(0, work=d, cfg={"subs": True}), "")


class HeartbeatTests(unittest.TestCase):
    """أمر ffmpeg طويل لازم يبان إنه شغال مش معلّق."""

    def test_long_ffmpeg_prints_a_heartbeat(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            V._run_ffmpeg(["sleep", "0.45"], "nap", every=0.15)
        out = buf.getvalue()
        self.assertIn("still running", out)
        self.assertIn("done in", out)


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
        self._orig_subfont = V._SUBFONT
        V._SUBFONT = None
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
        V._SUBFONT = self._orig_subfont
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

    def test_render_applies_the_subtitle_filter(self):
        # الفلتر كان بيتبني ويتنسي: subf كان باراميتر مش مستخدم، فالترجمة
        # ماكانتش بتترسم على الفيديو خالص.
        cmds = []
        real = V.subprocess.run

        def cap(cmd, *a, **k):
            cmds.append(cmd)
            return real(cmd, *a, **k)

        vtt = os.path.join(self.work, "0.vtt")
        with open(vtt, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nhello\n")
        V.subprocess.run = cap
        try:
            V._render_from_media(self.work, 0, 3.4, ",subtitles=" + vtt,
                                 640, 360, 25, CFG)
        finally:
            V.subprocess.run = real
        self.assertTrue(cmds)
        self.assertIn("subtitles=" + vtt, " ".join(cmds[-1]))

    def test_concat_generates_a_titled_intro(self):
        font = os.path.join(self._orig_base, "font.ttf")
        if not os.path.exists(font):
            self.skipTest("no font.ttf in the repo")
        shutil.copyfile(font, os.path.join(self.work, "font.ttf"))
        job = {"scenes": [{"narration": "a"}, {"narration": "b"}],
               "title": "الأهرامات: أسرار الحضارة المصرية القديمة"}
        for i in (0, 1):
            V.make_clip(i, work=self.work, cfg=CFG)
        intro = V.make_title_clip("intro", job, work=self.work, cfg=CFG)
        self.assertTrue(os.path.exists(intro))
        self.assertAlmostEqual(V.duration(intro), 2.0, delta=0.3)
        self.assertTrue(A.has_audio(intro))
        # النص بيترسم بملف ASS عن طريق libass، مش drawtext
        ass = os.path.join(self.work, "intro.ass")
        self.assertTrue(os.path.exists(ass))
        with open(ass, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("الأهرامات", body)
        self.assertIn("PlayResY: 360", body)
        final = V.concat_parts(job, work=self.work, cfg=CFG)
        self.assertAlmostEqual(job["intro_d"], 2.0, delta=0.3)
        # 2s intro + 3.4 + 3.4 + 2.5s outro - 3 crossfades of 0.5s
        self.assertAlmostEqual(V.duration(final), 9.8, delta=0.5)
        # التعليق لازم يبدأ قبل 0:02 عشان أول جملة تسمع من الأول
        self.assertLess(job["scene_starts"][0], 2.0)

    def test_concat_is_a_single_ffmpeg_pass(self):
        job = {"scenes": [{"narration": "a"}, {"narration": "b"}]}
        for i in (0, 1):
            V.make_clip(i, work=self.work, cfg=CFG)
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "sine=f=200:d=20", "-c:a", "libmp3lame",
                        os.path.join(self.work, "music.mp3")], check=True)
        cfg = dict(CFG, music=True)
        calls = []
        commands = []
        real = V._run_ffmpeg

        def counting(cmd, what, **kw):
            calls.append(what)
            commands.append(list(cmd))
            return real(cmd, what, **kw)

        V._run_ffmpeg = counting
        try:
            final = V.concat(job, work=self.work, cfg=cfg)
        finally:
            V._run_ffmpeg = real
        self.assertEqual(len(calls), 1, calls)      # تمريرة واحدة لكل التايم لاين
        self.assertNotIn(os.path.join(self.work, "music.mp3"), commands[0])
        self.assertNotIn("sidechaincompress", " ".join(commands[0]))
        self.assertTrue(A.has_audio(final))
        self.assertAlmostEqual(V.duration(final), 6.3, delta=0.4)
        self.assertTrue(os.path.exists(os.path.join(self.work, "narration.m4a")))
        for name in ("final_wm.mp4", "final_m.mp4", "final_ln.mp4", "final_sfx.mp4"):
            self.assertFalse(os.path.exists(os.path.join(self.work, name)), name)

    def test_missing_media_raises(self):
        with self.assertRaises(FileNotFoundError):
            V.make_clip(9, work=self.work, cfg=CFG)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg مش متاح")
class TitleFrameTests(unittest.TestCase):
    """أول فريم = كارت العنوان، ولازم يبان مش أسود.

    يوتيوب بياخد أول فريم كغلاف لو مفيش غلاف مخصص؛ الفيديو اللي اتنشر
    النهاردة غلافه طلع فريم أسود لأن الخلفية كانت غامقة.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # config.BASE سايب زي ما هو: منه بيجي الخط (font.ttf / assets/fonts).
        # الـwork بس في مجلد مؤقت.

    def _clip(self, rgb):
        from PIL import Image
        work = os.path.join(self.tmp.name, "w")
        os.makedirs(work, exist_ok=True)
        Image.new("RGB", (1280, 720), rgb).save(os.path.join(work, "0.jpg"))
        job = {"title": "فتية ناموا ٣٠٩ سنين.. ودرس في القدرة الإلهية",
               "scenes": [{}]}
        return V.make_title_clip("intro", job, work, {})

    def test_a_dark_scene_still_gives_a_visible_title_frame(self):
        out = self._clip((12, 14, 20))
        self.assertTrue(out and os.path.exists(out))
        lum = V.frame_brightness(out)
        self.assertIsNotNone(lum)
        self.assertGreaterEqual(lum, V.TITLE_MIN_BRIGHT,
                                "أول فريم طلع غامق (%.0f)" % lum)

    def test_a_bright_scene_is_kept_as_the_background(self):
        out = self._clip((210, 190, 160))
        lum = V.frame_brightness(out)
        self.assertIsNotNone(lum)
        self.assertGreaterEqual(lum, V.TITLE_MIN_BRIGHT)

    def test_frame_brightness_reads_a_real_clip(self):
        out = self._clip((40, 40, 40))
        self.assertGreaterEqual(V.frame_brightness(out), 0.0)
        self.assertLessEqual(V.frame_brightness(out), 255.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
