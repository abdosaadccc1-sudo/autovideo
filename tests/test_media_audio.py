#!/usr/bin/env python3
"""make_audio_edge: بيقرا الصوت والسرعة من cfg اللي بيتمرر له.

الخطأ اللي الملف ده بيمنعه: build.py كان بينادي
`make_audio_edge(i, scene, work, cfg=cfg)` والدالة مكانتش بتقبل `cfg` خالص،
فأول مشهد صوت في أي مهمة كان بيرمي TypeError بعد ما الصور تخلص.
"""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.media import audio


class NormalizeTests(unittest.TestCase):
    def test_digits_become_words(self):
        from autovideo.media.audio import normalize_for_tts
        out = normalize_for_tts("اقرأ 100 مرة و3 مرات")
        self.assertNotIn("100", out)
        self.assertIn("وَاحِد صِفْر صِفْر", out)
        self.assertIn("ثَلَاثَة", out)

    def test_symbols_and_latin_and_tatweel_are_handled(self):
        from autovideo.media.audio import normalize_for_tts
        out = normalize_for_tts("قال النبي ﷺ: هذا Quran text ـــ طيب")
        self.assertIn("صَلَّى اللهُ عَلَيْهِ وَسَلَّمَ", out)
        self.assertNotIn("Quran", out)
        self.assertNotIn("\u0640", out)

    def test_keeps_the_diacritics_that_make_pronunciation_right(self):
        from autovideo.media.audio import normalize_for_tts
        src = "وَمَا أَرْسَلْنَاكَ إِلَّا رَحْمَةً لِلْعَالَمِينَ"
        self.assertEqual(normalize_for_tts(src), src)

    def test_the_default_voice_is_the_one_the_owner_picked(self):
        from autovideo.media import audio
        self.assertEqual(audio.DEFAULT_VOICE, "ar-AE-HamdanNeural")


class MakeAudioEdgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_edge(self, cfg, **kw):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            out = cmd[cmd.index("--write-media") + 1]
            with open(out, "wb") as f:
                f.write(b"x" * 2000)
            return mock.Mock(returncode=0)

        with mock.patch.object(audio.subprocess, "run", fake_run):
            path = audio.make_audio_edge(0, {"narration": "نص المشهد"},
                                         self.work, cfg=cfg, **kw)
        self.assertTrue(os.path.isfile(path))
        return calls[0]

    def test_cfg_keyword_is_accepted_and_used(self):
        cmd = self.run_edge({"voice": "ar-EG-SalmaNeural", "voice_rate": "+10%"})
        self.assertIn("ar-EG-SalmaNeural", cmd)
        self.assertIn("--rate=+10%", cmd)

    def test_defaults_are_the_saudi_voice_at_a_slower_rate(self):
        cmd = self.run_edge({})
        self.assertIn("ar-AE-HamdanNeural", cmd)
        self.assertIn("--rate=-20%", cmd)
        self.assertIn("--pitch=-2Hz", cmd)

    def test_legacy_tts_rate_key_still_works(self):
        cmd = self.run_edge({"tts_rate": "+5%"})
        self.assertIn("--rate=+5%", cmd)

    def test_explicit_voice_wins_over_cfg(self):
        cmd = self.run_edge({"voice": "from-cfg"}, voice="explicit")
        self.assertIn("explicit", cmd)
        self.assertNotIn("from-cfg", cmd)

    def test_tts_timeout_is_capped(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(kwargs)
            out = cmd[cmd.index("--write-media") + 1]
            with open(out, "wb") as f:
                f.write(b"x" * 2000)
            return mock.Mock(returncode=0)

        with mock.patch.object(audio.subprocess, "run", fake_run):
            audio.make_audio_edge(0, {"narration": "نص"}, self.work, cfg={})
        self.assertEqual(calls[0]["timeout"], audio.TTS_TIMEOUT)
        self.assertLessEqual(audio.TTS_TIMEOUT, 180)

    def test_missing_text_is_permanent(self):
        with self.assertRaises(PermanentError):
            audio.make_audio_edge(0, {}, self.work, cfg={})

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_the_synthesis_line_has_voice_chars_and_seconds(self):
        real_run = audio.subprocess.run

        def fake_run(cmd, **kwargs):
            if cmd and cmd[0] == "ffprobe":
                return real_run(cmd, **kwargs)      # القياس يمشي على الحقيقي
            out = cmd[cmd.index("--write-media") + 1]
            real_run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                      "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                      "-t", "2.0", out], check=True)
            return mock.Mock(returncode=0)

        buf = io.StringIO()
        with mock.patch.object(audio.subprocess, "run", fake_run):
            with contextlib.redirect_stdout(buf):
                audio.make_audio_edge(0, {"narration": "نص المشهد"}, self.work,
                                      cfg={"voice": "ar-EG-SalmaNeural",
                                           "voice_rate": "-8%"})
        line = buf.getvalue().strip().splitlines()[-1]
        self.assertTrue(line.startswith("TTS ar-EG-SalmaNeural scene 1: 9 chars,"), line)
        self.assertIn("2.0s", line)

    def test_an_error_fallback_marks_the_scene_as_mixed(self):
        # صوت بديل بسبب خطأ (مش سكوت) برضه فيديو بصوتين: لازم يتعلّم ويتوقف عن النشر
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                raise audio.subprocess.CalledProcessError(1, cmd, stderr="bad voice")
            out = cmd[cmd.index("--write-media") + 1]
            with open(out, "wb") as f:
                f.write(b"x" * 2000)
            return mock.Mock(returncode=0)

        scene = {"narration": "نص"}
        buf = io.StringIO()
        with mock.patch.object(audio.subprocess, "run", fake_run):
            with contextlib.redirect_stdout(buf):
                audio.make_audio_edge(0, scene, self.work, cfg={"voice": "bad-voice"})
        self.assertTrue(scene.get("voice_fallback"))
        self.assertEqual(scene.get("voice"), audio.VOICE_FALLBACK)
        self.assertIn("MIXED VOICE: scene 1 narrated by %s after bad-voice failed"
                      % audio.VOICE_FALLBACK, buf.getvalue())

    def test_the_line_names_the_voice_that_actually_spoke(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                raise audio.subprocess.CalledProcessError(1, cmd, stderr="bad voice")
            out = cmd[cmd.index("--write-media") + 1]
            with open(out, "wb") as f:
                f.write(b"x" * 2000)
            return mock.Mock(returncode=0)

        buf = io.StringIO()
        with mock.patch.object(audio.subprocess, "run", fake_run):
            with contextlib.redirect_stdout(buf):
                audio.make_audio_edge(0, {"narration": "نص"}, self.work,
                                      cfg={"voice": "bad-voice"})
        self.assertIn("TTS %s scene 1:" % audio.VOICE_FALLBACK, buf.getvalue())


if __name__ == "__main__":
    unittest.main()
