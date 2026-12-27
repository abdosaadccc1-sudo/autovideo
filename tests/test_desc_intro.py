#!/usr/bin/env python3
"""وصف الفيديو: الفصول لازم تبدأ بعد المقدمة الحقيقية مش من الصفر."""
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import config
from autovideo.publish import desc


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg مش متاح — اختبارات الفيديو بتتخطى")
class IntroOffsetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # addCleanup بيتشغّل حتى لو setUp وقع، فـ config.BASE مابيفضلش متغيّر
        # لتست تاني (ده اللي كان بيوقّع AdhkarDirTests على الـrunner).
        self._orig = (config.BASE, config.WORK)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(setattr, config, "BASE", self._orig[0])
        self.addCleanup(setattr, config, "WORK", self._orig[1])
        config.BASE = self.tmp.name
        config.WORK = self.tmp.name
        for i in range(3):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                            "-f", "lavfi", "-i", "sine=frequency=220:duration=3",
                            "-c:a", "libmp3lame",
                            os.path.join(self.tmp.name, "%d.mp3" % i)], check=True)


    def test_chapters_are_offset_by_the_real_intro(self):
        job = {"description": "وصف", "chapters": ["أ", "ب", "ج"], "intro_d": 3.0}
        out = desc._base_desc(job)
        self.assertIn("0:09", out)          # 3 + 3.4 + 3.4

    def test_no_intro_starts_chapters_earlier(self):
        job = {"description": "وصف", "chapters": ["أ", "ب", "ج"]}
        out = desc._base_desc(job)
        self.assertIn("0:03", out)
        self.assertNotIn("0:09", out)


class SourceShapeTests(unittest.TestCase):
    """المصادر بتيجي dict أو نص: الشكلين مايوقّعوش الوصف.

    السجل الحقيقي (state.json على main) كان فيه
    sources: ["سورة الكهف: الآيات ٩ إلى ٢٦"]، و`x.get("url")` رمى
    AttributeError: 'str' object has no attribute 'get' قبل أي طلب رفع،
    فوقّع يوتيوب وفيسبوك مع بعض.
    """

    def test_plain_string_sources_do_not_raise(self):
        out = desc._base_desc({"description": "وصف",
                               "sources": ["سورة الكهف: الآيات ٩ إلى ٢٦"]})
        self.assertIn("سورة الكهف", out)
        self.assertIn("مراجع", out)

    def test_dict_sources_keep_their_links(self):
        out = desc._base_desc({"description": "وصف",
                               "sources": [{"title": "ويكي", "url": "https://ar.wikipedia.org/x"}]})
        self.assertIn("https://ar.wikipedia.org/x", out)

    def test_mixed_and_empty_sources_are_safe(self):
        for sources in ([], [""], [{"title": "بلا رابط"}, "نص"], None):
            out = desc._base_desc({"description": "وصف", "sources": sources})
            self.assertIn("وصف", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
