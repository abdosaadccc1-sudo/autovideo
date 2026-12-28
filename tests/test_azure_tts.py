#!/usr/bin/env python3
"""Azure TTS: المفتاح، الحصة، التهريب، والرجوع للصوت المجاني."""
import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import helpers  # noqa: F401

from autovideo.media import audio, azure_tts

HAVE_FFMPEG = bool(shutil.which("ffmpeg"))


class Resp:
    def __init__(self, status=200, content=b""):
        self.status_code = status
        self.content = content


def mp3_bytes(secs=1.2):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "a.mp3")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=f=300:d=%s" % secs, "-ar", "24000", "-ac", "1",
                    "-b:a", "48k", p], check=True)
    with open(p, "rb") as f:
        data = f.read()
    shutil.rmtree(d, ignore_errors=True)
    return data


class FakeRequests:
    RequestException = Exception

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, data=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "data": data})
        if not self.responses:
            return Resp(200, b"")
        return self.responses.pop(0)


CFG = {"azure_speech_key": "k", "azure_speech_region": "westeurope"}


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AzureTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._orig = (azure_tts.requests, azure_tts.time.sleep, azure_tts._last["t"])
        azure_tts.time.sleep = lambda s: None
        azure_tts.reset()
        self.audio_bytes = mp3_bytes()

    def tearDown(self):
        azure_tts.requests = self._orig[0]
        azure_tts.time.sleep = self._orig[1]
        azure_tts._last["t"] = self._orig[2]
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_ssml_escapes_quotes_and_ampersands(self):
        text = 'قال "لا" & <b> ثم سأل؟'
        body = azure_tts.ssml(text, cfg=CFG)
        self.assertIn("&quot;", body)
        self.assertIn("&amp;", body)
        self.assertIn("&lt;b&gt;", body)
        root = ET.fromstring(body)          # XML سليم = الطلب مش هيكسر
        self.assertIn('قال "لا" & <b> ثم سأل؟', "".join(root.itertext()))

    def test_429_then_success(self):
        fake = FakeRequests([Resp(429), Resp(200, self.audio_bytes)])
        azure_tts.requests = fake
        logs = []
        path = azure_tts.make_audio(3, {"narration": "نص المشهد"}, self.dir, CFG,
                                    log=logs.append)
        self.assertTrue(path and os.path.exists(path))
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("429", " ".join(logs))

    def test_characters_and_duration_are_logged(self):
        azure_tts.requests = FakeRequests([Resp(200, self.audio_bytes)])
        logs = []
        azure_tts.make_audio(3, {"narration": "نص المشهد"}, self.dir, CFG, log=logs.append)
        line = [m for m in logs if m.startswith("TTS ")][-1]
        self.assertIn(CFG.get("azure_voice", "") or "scene 4:", line)
        self.assertIn("scene 4:", line)
        self.assertIn("9 chars", line)
        self.assertRegex(line, r"\d+\.\d+s")

    def test_vtt_is_written_for_the_captions(self):
        azure_tts.requests = FakeRequests([Resp(200, self.audio_bytes)])
        azure_tts.make_audio(0, {"narration": "كلمة " * 14}, self.dir, CFG,
                             log=lambda m: None)
        vtt = os.path.join(self.dir, "0.vtt")
        self.assertTrue(os.path.exists(vtt))
        body = open(vtt, encoding="utf-8").read()
        self.assertTrue(body.startswith("WEBVTT"))
        self.assertIn("-->", body)

    def test_per_scene_duration_comes_out(self):
        azure_tts.requests = FakeRequests([Resp(200, self.audio_bytes)])
        path = azure_tts.make_audio(0, {"narration": "نص"}, self.dir, CFG,
                                    log=lambda m: None)
        self.assertAlmostEqual(audio.duration(path), 1.2, delta=0.4)

    def test_auth_error_does_not_retry(self):
        fake = FakeRequests([Resp(401), Resp(200, self.audio_bytes)])
        azure_tts.requests = fake
        self.assertIsNone(azure_tts.make_audio(0, {"narration": "نص"}, self.dir, CFG,
                                              log=lambda m: None))
        self.assertEqual(len(fake.calls), 1)

    def test_requests_are_throttled(self):
        sleeps = []
        azure_tts.time.sleep = sleeps.append
        azure_tts.reset()
        azure_tts._throttle()
        azure_tts._throttle()
        self.assertTrue(sleeps and sleeps[0] > 0,
                        "الطلب التاني لازم يستنى لحد 3 ثواني")


class ProviderChoiceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.calls = []
        self._orig = audio.make_audio_edge

        def fake_edge(i, scene, work=None, cfg=None, **kw):
            self.calls.append("edge")
            p = os.path.join(self.dir, "%d.mp3" % i)
            open(p, "wb").write(b"x" * 2000)
            return p

        audio.make_audio_edge = fake_edge

    def tearDown(self):
        audio.make_audio_edge = self._orig
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_missing_key_falls_back_to_the_free_voice(self):
        logs = []
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            audio.make_audio(0, {"narration": "نص"}, self.dir, {"tts_provider": "azure"})
        self.assertEqual(self.calls, ["edge"])
        self.assertIn("no key/region", buf.getvalue())

    def test_azure_failure_falls_back_for_that_scene(self):
        orig = azure_tts.make_audio
        azure_tts.make_audio = lambda *a, **k: None
        try:
            import contextlib
            import io
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                audio.make_audio(0, {"narration": "نص"}, self.dir,
                                 {"azure_speech_key": "k", "azure_speech_region": "r"})
        finally:
            azure_tts.make_audio = orig
        self.assertEqual(self.calls, ["edge"])
        self.assertIn("falling back to edge-tts", buf.getvalue())

    def test_edge_provider_skips_azure(self):
        audio.make_audio(0, {"narration": "نص"}, self.dir, {"tts_provider": "edge"})
        self.assertEqual(self.calls, ["edge"])


if __name__ == "__main__":
    unittest.main()
