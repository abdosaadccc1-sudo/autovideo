#!/usr/bin/env python3
"""desc.more_block: بلوك «شوف كمان» من سجل النشر نفسه.

الحراسة: مفيش لينك لنفس الفيديو، مفيش خلط بين العائلات، ومفيش بلوك بلينك
واحد (بيقرا كإعلان). وأي سجل تالف بيرجع بلوك فاضي مش استثناء.
"""
import json
import tempfile
import unittest
from pathlib import Path

import helpers

from autovideo import history
from autovideo.publish import desc


class MoreBlockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "history.json")
        self._orig = history.HIST_FILE
        history.HIST_FILE = self.path

    def tearDown(self):
        history.HIST_FILE = self._orig
        self.tmp.cleanup()

    def _write(self, rows):
        Path(self.path).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    def test_links_same_family_newest_first(self):
        self._write([
            {"title": "قصة نوح", "yt": "AAA", "kind": "video@08:30"},
            {"title": "قصة يونس", "yt": "BBB", "kind": "video@08:30"},
            {"title": "أذكار الصباح", "yt": "CCC", "kind": "adhkar@05:30"},
        ])
        out = desc.more_block({"kind": "video@08:30", "video_id": "ZZZ"})
        self.assertIn("https://youtu.be/BBB", out)
        self.assertIn("https://youtu.be/AAA", out)
        self.assertNotIn("CCC", out)            # عائلة تانية
        self.assertLess(out.index("BBB"), out.index("AAA"))   # الأحدث الأول

    def test_never_links_itself(self):
        self._write([
            {"title": "قصة نوح", "yt": "AAA", "kind": "video@08:30"},
            {"title": "قصة يونس", "yt": "BBB", "kind": "video@08:30"},
            {"title": "قصة هود", "yt": "DDD", "kind": "video@08:30"},
        ])
        out = desc.more_block({"kind": "video@08:30", "video_id": "BBB"})
        self.assertNotIn("BBB", out)
        self.assertIn("DDD", out)
        self.assertIn("AAA", out)

    def test_one_link_is_not_a_block(self):
        self._write([{"title": "قصة نوح", "yt": "AAA", "kind": "video@08:30"}])
        self.assertEqual(desc.more_block({"kind": "video@08:30", "video_id": "ZZZ"}), "")

    def test_missing_history_file_is_empty(self):
        self.assertEqual(desc.more_block({"kind": "video@08:30"}), "")

    def test_broken_history_file_is_empty(self):
        Path(self.path).write_text("{ not a list", encoding="utf-8")
        self.assertEqual(desc.more_block({"kind": "video@08:30"}), "")

    def test_cap_at_three(self):
        self._write([{"title": "t%d" % i, "yt": "V%d" % i, "kind": "video@08:30"}
                     for i in range(6)])
        out = desc.more_block({"kind": "video@08:30", "video_id": "ZZZ"})
        self.assertEqual(out.count("https://youtu.be/"), 3)

    def test_build_desc_includes_block_for_youtube(self):
        self._write([
            {"title": "قصة نوح", "yt": "AAA", "kind": "video@08:30"},
            {"title": "قصة يونس", "yt": "BBB", "kind": "video@08:30"},
        ])
        job = {"title": "قصة هود", "description": "وصف", "kind": "video@08:30",
               "video_id": "ZZZ", "hashtags": []}
        out = desc.build_desc(job, "yt")
        self.assertIn("شوف كمان", out)
        self.assertIn("youtu.be/BBB", out)


if __name__ == "__main__":
    unittest.main()
