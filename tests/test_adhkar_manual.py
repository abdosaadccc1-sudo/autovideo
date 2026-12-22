#!/usr/bin/env python3
"""adhkar/manual.py: نشر ذكر واحد من اللوحة."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.adhkar import library, manual

DATA = [{"category": "أذكار الصباح", "audio": "/a.mp3",
         "array": [{"id": 1, "text": "ذكر أول", "count": 3}]}]


class ManualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = os.path.join(self.tmp.name, "adhkar_raw_1.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self._orig = library.RAW_FILE
        library.RAW_FILE = self.raw

    def tearDown(self):
        library.RAW_FILE = self._orig
        self.tmp.cleanup()

    def test_publish_maps_platforms(self):
        seen = {}
        with mock.patch.object(manual.adhkar_publish, "publish_youtube",
                               lambda p, t, d: seen.setdefault("yt", (p, t)) or "id"), \
             mock.patch.object(manual.adhkar_publish, "publish_facebook",
                               lambda p, t, d: seen.setdefault("fb", (p, t)) or "id"), \
             mock.patch.object(manual.instagram, "upload_instagram_reel",
                               lambda j, p, c: seen.setdefault("ig", c.get("ig_caption")) or "id"):
            self.assertTrue(manual.publish("yt", "/v.mp4", "عنوان", "وصف", {}))
            self.assertTrue(manual.publish("fb", "/v.mp4", "عنوان", "وصف", {}))
            self.assertTrue(manual.publish("ig", "/v.mp4", "عنوان", "وصف", {}))
        self.assertEqual(seen["yt"], ("/v.mp4", "عنوان"))
        self.assertEqual(seen["ig"], "وصف")

    def test_tiktok_writes_desc_and_uses_returncode(self):
        class R:
            returncode = 0
        calls = []
        def runner(cmd, **kw):
            calls.append(cmd)
            return R()
        orig_base = manual.config.BASE
        manual.config.BASE = self.tmp.name
        try:
            self.assertTrue(manual.publish("tt", "/v.mp4", "t", "وصف", {}, runner=runner))
            self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "tiktok_desc.txt")))
        finally:
            manual.config.BASE = orig_base
        self.assertEqual(calls[0][-2:], ["/v.mp4", os.path.join(self.tmp.name, "tiktok_desc.txt")])

    def test_preview_writes_image_and_stops(self):
        out = os.path.join(self.tmp.name, "p.png")
        with mock.patch.object(manual.reel, "make_image",
                               lambda c, t, n, p: (Path(p).write_bytes(b"img"), (1, 50))[1]):
            self.assertEqual(manual.main(["--cat", "0", "--dhikr", "1", "--preview", out]), 0)
        self.assertTrue(os.path.exists(out))

    def test_generation_failure_exits(self):
        class R:
            returncode = 1
            stdout = ""
            stderr = "boom"
        with self.assertRaises(SystemExit):
            manual.main(["--cat", "0", "--dhikr", "1"], runner=lambda c, **k: R())

    def test_no_platforms_saves_only(self):
        class R:
            returncode = 0
            stdout = "VIDEO: /tmp/x.mp4\n"
            stderr = ""
        self.assertEqual(manual.main(["--cat", "0", "--dhikr", "1"],
                                     runner=lambda c, **k: R()), 0)

    def test_failed_platform_returns_one(self):
        class R:
            returncode = 0
            stdout = "VIDEO: /tmp/x.mp4\n"
            stderr = ""
        with mock.patch.object(manual.adhkar_publish, "publish_youtube", lambda *a: None):
            self.assertEqual(manual.main(["--cat", "0", "--dhikr", "1", "--platforms", "yt"],
                                         runner=lambda c, **k: R()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
