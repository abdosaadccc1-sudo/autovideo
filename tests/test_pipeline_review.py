#!/usr/bin/env python3
"""مرحلة السكربت: بلوك المراجعة اللي بيتطبع، والملف اللي بيترفع أرتيفاكت."""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import config
from autovideo.pipeline import build, review

JOB = {
    "topic": "الأهرامات (Pyramids)",
    "title": "أسرار الأهرامات",
    "description": "وصف الفيديو",
    "sources": ["https://example.org/a"],
    "scenes": [{"narration": "المشهد الأول"}, {"narration": "المشهد الثاني"},
               {"narration": "المشهد الثالث"}],
}


class StageTests(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop("AV_STAGE", None)

    def tearDown(self):
        os.environ.pop("AV_STAGE", None)
        if self._env is not None:
            os.environ["AV_STAGE"] = self._env

    def test_default_is_full(self):
        self.assertEqual(build.stage({}), "full")

    def test_env_selects_script(self):
        os.environ["AV_STAGE"] = "script"
        self.assertEqual(build.stage({}), "script")

    def test_cfg_key_is_honoured(self):
        self.assertEqual(build.stage({"stage": "script"}), "script")

    def test_unknown_value_means_full(self):
        os.environ["AV_STAGE"] = "video"
        self.assertEqual(build.stage({}), "full")


class ReviewTextTests(unittest.TestCase):
    def test_block_has_topic_title_count_and_every_scene(self):
        text = review.review_text(JOB)
        self.assertIn("==== SCRIPT REVIEW ====", text)
        self.assertIn("TOPIC: الأهرامات (Pyramids)", text)
        self.assertIn("TITLE: أسرار الأهرامات", text)
        self.assertIn("SCENES: 3", text)
        self.assertIn("1. المشهد الأول", text)
        self.assertIn("3. المشهد الثالث", text)

    def test_empty_job_does_not_break(self):
        text = review.review_text({})
        self.assertIn("SCENES: 0", text)


class ReviewFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self._orig = config.BASE
        config.BASE = self.base

    def tearDown(self):
        config.BASE = self._orig
        self.tmp.cleanup()

    def test_file_is_written_with_everything_readable(self):
        path = review.write(JOB)
        self.assertEqual(path, os.path.join(self.base, review.REVIEW_FILE))
        with open(path, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("أسرار الأهرامات", body)
        self.assertIn("المشهد الثاني", body)
        self.assertIn("وصف الفيديو", body)
        self.assertIn("example.org", body)
        self.assertFalse(os.path.exists(path + ".tmp"))

    def test_explicit_path_wins(self):
        other = os.path.join(self.base, "out.md")
        self.assertEqual(review.write(JOB, other), other)
        self.assertTrue(os.path.exists(other))


if __name__ == "__main__":
    unittest.main()
