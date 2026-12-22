#!/usr/bin/env python3
"""وصف الفيديو: الفصول لازم تبدأ بعد المقدمة الحقيقية مش من الصفر."""
import os
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import config
from autovideo.publish import desc


class IntroOffsetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (config.BASE, config.WORK)
        config.BASE = self.tmp.name
        config.WORK = self.tmp.name
        for i in range(3):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                            "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
                            "-c:a", "libmp3lame",
                            os.path.join(self.tmp.name, "%d.mp3" % i)], check=True)

    def tearDown(self):
        (config.BASE, config.WORK) = self._orig
        self.tmp.cleanup()

    def test_chapters_are_offset_by_the_real_intro(self):
        job = {"description": "وصف", "chapters": ["أ", "ب", "ج"], "intro_d": 3.0}
        out = desc._base_desc(job)
        self.assertIn("0:09", out)          # 3 + 3.4 + 3.4

    def test_no_intro_starts_chapters_earlier(self):
        job = {"description": "وصف", "chapters": ["أ", "ب", "ج"]}
        out = desc._base_desc(job)
        self.assertIn("0:03", out)
        self.assertNotIn("0:09", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)


