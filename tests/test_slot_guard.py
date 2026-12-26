#!/usr/bin/env python3
"""قفل السلوت: نفس النوع مايتنشرش مرتين في نفس اليوم."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import history


class SlotGuardTests(unittest.TestCase):
    def setUp(self):
        # helpers بيقفل القفل لكل الاختبارات؛ هنا بنشغله لأنه هو موضوع الاختبار.
        self._guard = os.environ.pop("AV_NO_SLOT_GUARD", None)
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "history.json")

    def tearDown(self):
        if self._guard is not None:
            os.environ["AV_NO_SLOT_GUARD"] = self._guard
        self.tmp.cleanup()

    def write(self, records):
        Path(self.path).write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

    def test_same_kind_today_is_true(self):
        today = time.strftime("%Y-%m-%d")
        self.write([{"kind": "quran", "date": today + " 09:30"}])
        self.assertTrue(history.published_today("quran", path=self.path))

    def test_yesterday_is_false(self):
        day = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        self.write([{"kind": "quran", "date": day + " 09:30"}])
        self.assertFalse(history.published_today("quran", path=self.path))

    def test_other_kind_today_is_false(self):
        today = time.strftime("%Y-%m-%d")
        self.write([{"kind": "adhkar", "date": today + " 05:30"}])
        self.assertFalse(history.published_today("quran", path=self.path))

    def test_nothing_published_today_is_false(self):
        self.write([])
        self.assertFalse(history.published_today("quran", path=self.path))

    def test_kind_survives_history_add(self):
        job = {"kind": "quotes", "title": "t", "topic": "t", "hist_id": 7}
        self.assertTrue(history.add(job, build_desc_fn=lambda j, p=None: "d",
                                    custom={}, path=self.path))
        self.assertEqual(history.load(self.path)[0]["kind"], "quotes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
