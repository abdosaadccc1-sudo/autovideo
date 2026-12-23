#!/usr/bin/env python3
"""التسجيل المنزّل لازم يكون صوت حقيقي قبل ما يتسلّم لـffprobe.

الحالة اللي بيمنعها: raw.githubusercontent رجّع صفحة HTML أو جسم فاضي،
وffprobe مات بكود 1 من غير رسالة، والأذكار وقفت من غير سبب واضح.
"""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.adhkar import reel_video

MP3 = b"ID3" + b"\x00" * 30000
HTML = b"<!DOCTYPE html><html><body>404: Not Found</body></html>" + b" " * 30000


class _Resp:
    def __init__(self, body, ctype="audio/mpeg"):
        self._body = body
        self.headers = {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = os.path.join(self.tmp.name, "a.mp3")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def _fetch(self, bodies, probe=None, attempts=2):
        bodies = list(bodies)
        seen = {"n": 0}

        def opener(url):
            body, ctype = bodies[min(seen["n"], len(bodies) - 1)]
            seen["n"] += 1
            return _Resp(body, ctype)

        probed = []

        def fake_probe(path):
            probed.append(path)
            if probe is not None:
                return probe(path)
            return 12.5

        try:
            out = reel_video.fetch_audio("a.mp3", self.dest, opener=opener,
                                         log=self.logs.append, probe=fake_probe,
                                         attempts=attempts)
            return out, probed, None
        except RuntimeError as e:
            return None, probed, e

    def test_an_html_page_is_rejected_and_never_reaches_ffprobe(self):
        out, probed, err = self._fetch([(HTML, "text/html")])
        self.assertIsNone(out)
        self.assertEqual(probed, [], "مافيش ffprobe على ملف مش صوت")
        self.assertIsNotNone(err)
        msg = str(err)
        self.assertIn("raw.githubusercontent.com", msg)
        self.assertIn("/main/a.mp3", msg)
        self.assertIn("text/html", msg)
        self.assertIn("first bytes", msg)
        self.assertIn("text/html", msg)

    def test_an_empty_body_is_rejected(self):
        out, probed, err = self._fetch([(b"", "audio/mpeg")])
        self.assertIsNone(out)
        self.assertEqual(probed, [])
        self.assertIn("empty body", str(err))

    def test_a_json_error_body_is_rejected(self):
        out, probed, err = self._fetch([(b'{"message": "Not Found"}' + b" " * 30000,
                                         "application/json")])
        self.assertIsNone(out)
        self.assertEqual(probed, [])

    def test_a_valid_download_passes(self):
        out, probed, err = self._fetch([(MP3, "audio/mpeg")])
        self.assertIsNone(err)
        self.assertEqual(out, self.dest)
        self.assertEqual(len(probed), 1)
        self.assertTrue(os.path.exists(self.dest))

    def test_a_retry_after_a_bad_body_succeeds(self):
        out, probed, err = self._fetch([(HTML, "text/html"), (MP3, "audio/mpeg")])
        self.assertIsNone(err)
        self.assertEqual(out, self.dest)
        self.assertEqual(len(probed), 1)

    def test_a_file_ffprobe_cannot_read_is_rejected(self):
        def broken(path):
            raise RuntimeError("ffprobe said no")
        out, probed, err = self._fetch([(MP3, "audio/mpeg")], probe=broken)
        self.assertIsNone(out)
        self.assertIn("ffprobe could not read it", str(err))

    def test_a_zero_length_duration_is_rejected(self):
        out, probed, err = self._fetch([(MP3, "audio/mpeg")], probe=lambda p: 0.0)
        self.assertIsNone(out)
        self.assertIn("out of range", str(err))


if __name__ == "__main__":
    unittest.main()
