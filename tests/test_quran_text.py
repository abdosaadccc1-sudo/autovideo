#!/usr/bin/env python3
"""quran/text.py: أوصاف التلاوات."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import text

LINKS = {"yt": {"url": "https://youtube.com/@a"}, "fb": {"handle": "@fbh"},
         "tt": {"url": ""}, "ig": {"handle": "@igh"}}


class TextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.social = os.path.join(self.tmp.name, "social_links.json")
        Path(self.social).write_text(json.dumps(LINKS, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_description_has_range_and_source(self):
        d = text.build_description("سورة البقرة", 1, 5, "محمود خليل الحصري", path=self.social)
        self.assertIn("سورة البقرة - الآيات 1 إلى 5", d)
        self.assertIn("بصوت محمود خليل الحصري", d)
        self.assertIn("مصدر التسجيل: MP3Quran", d)
        self.assertIn("#قرآن", d)
        self.assertIn("تابعنا على كل المنصات", d)

    def test_description_without_social_file(self):
        d = text.build_description("سورة", 1, 2, "قارئ",
                                   path=os.path.join(self.tmp.name, "missing.json"))
        self.assertNotIn("تابعنا على كل المنصات", d)

    def test_reciter_bracket_is_dropped(self):
        d = text.build_description("س", 1, 2, "قارئ (مرتل)", path=self.social)
        self.assertIn("بصوت قارئ\n", d)
        self.assertNotIn("(مرتل)", d)

    def test_short_description_fits_tiktok(self):
        s = text.short_description("سورة البقرة", 1, 20, "عبد الله الجهني")
        self.assertLessEqual(len(s), 150)
        self.assertIn("@ahmeedsaad25", s)

    def test_ig_caption_uses_handles(self):
        cap = text.ig_caption("سورة", 1, 3, "قارئ", path=self.social)
        self.assertIn("@fbh", cap)
        self.assertIn("@igh", cap)
        self.assertLessEqual(len(cap), 2200)

    def test_tag_removes_diacritics_and_spaces(self):
        self.assertEqual(text._tag("سُورَة البقرة!"), "#سورة_البقرة")

    def test_tags_are_unique(self):
        tags = text._tags("سورة", "سورة")
        self.assertEqual(len(tags), len(set(tags)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
