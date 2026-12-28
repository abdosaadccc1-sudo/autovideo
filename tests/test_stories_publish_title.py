#!/usr/bin/env python3
"""العنوان والغلاف في نشر القصص: عربي من المانيفست، ومفيش احتياطي اسم ملف.

الحلقة الأولى اتنشرت بعنوان "ashab-al-ukhdud-v2" على يوتيوب وفيسبوك لأن
publish_all رجع لاسم الملف لما المانيفست مكانش فيه title.
"""
import json
import os
import tempfile
import unittest

from autovideo.media import thumbnails
from autovideo.stories import fix_meta
from autovideo.stories import publish_all


class TitleTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.mp4 = os.path.join(self.dir, "ashab-al-ukhdud-v2.mp4")
        open(self.mp4, "wb").close()

    def _manifest(self, data):
        with open(os.path.join(self.dir, "ashab-al-ukhdud-v2.json"), "w",
                  encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_the_manifest_title_wins(self):
        self._manifest({"title": "أصحاب الأخدود | حكايات النور"})
        self.assertEqual(publish_all.resolve_title("", self.mp4),
                         "أصحاب الأخدود | حكايات النور")

    def test_the_cli_title_wins_over_the_manifest(self):
        self._manifest({"title": "قديم"})
        self.assertEqual(publish_all.resolve_title("جديد", self.mp4), "جديد")

    def test_a_manifest_without_a_title_fails_instead_of_using_the_filename(self):
        self._manifest({"mode": "sample"})
        with self.assertRaises(SystemExit):
            publish_all.resolve_title("", self.mp4)

    def test_no_manifest_fails(self):
        with self.assertRaises(SystemExit):
            publish_all.resolve_title("", self.mp4)

    def test_a_latin_title_is_refused(self):
        self._manifest({"title": "ashab-al-ukhdud-v2"})
        with self.assertRaises(SystemExit):
            publish_all.resolve_title("", self.mp4)


class CoverTextTests(unittest.TestCase):
    def test_latin_text_is_never_drawn_on_the_cover(self):
        self.assertEqual(thumbnails._arabic_only("ashab-al-ukhdud-v2"), "")
        self.assertEqual(thumbnails._arabic_only("أصحاب الأخدود"), "أصحاب الأخدود")

    def test_cover_lines_never_carry_a_latin_title(self):
        lines = thumbnails.cover_lines({"title": "ashab-al-ukhdud-v2"})
        joined = " ".join(lines)
        self.assertNotIn("ukhdud", joined)
        self.assertTrue(all(any("\u0600" <= ch <= "\u06ff" for ch in ln) for ln in lines),
                        lines)


class DescriptionTests(unittest.TestCase):
    def test_the_description_has_no_filename_and_the_series_line(self):
        text = fix_meta.build_description("قصة أصحاب الأخدود كما وردت في صحيح مسلم")
        self.assertNotIn("ashab-al-ukhdud", text)
        self.assertIn("من سلسلة", text)
        self.assertIn("#حكايات_النور", text)
        self.assertTrue(text.startswith("قصة أصحاب الأخدود"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
