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

    def test_same_slot_today_is_true(self):
        today = time.strftime("%Y-%m-%d")
        self.write([{"kind": "adhkar@05:30", "date": today + " 05:31"}])
        self.assertTrue(history.published_today("adhkar@05:30", path=self.path))

    def test_yesterday_is_false(self):
        day = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
        self.write([{"kind": "adhkar@05:30", "date": day + " 05:31"}])
        self.assertFalse(history.published_today("adhkar@05:30", path=self.path))

    def test_other_kind_today_is_false(self):
        today = time.strftime("%Y-%m-%d")
        self.write([{"kind": "adhkar@05:30", "date": today + " 05:31"}])
        self.assertFalse(history.published_today("quran@05:30", path=self.path))

    def test_same_kind_in_another_slot_passes(self):
        # أذكار الصباح مايمنعش أذكار المساء: المفتاح سلوت مش نوع.
        today = time.strftime("%Y-%m-%d")
        self.write([{"kind": "adhkar@05:30", "date": today + " 05:31"}])
        self.assertFalse(history.published_today("adhkar@17:30", path=self.path))
        self.assertFalse(history.published_today("adhkar@21:30", path=self.path))

    def test_nothing_published_today_is_false(self):
        self.write([])
        self.assertFalse(history.published_today("adhkar@05:30", path=self.path))

    def test_corrupt_history_fails_closed(self):
        Path(self.path).write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "history unavailable"):
            history.published_today("adhkar@05:30", path=self.path)

    def test_original_worker_slot_is_used_after_runner_delay(self):
        old = os.environ.get("AV_SLOT_AT")
        os.environ["AV_SLOT_AT"] = "2026-12-28T15:00:00Z"
        try:
            self.write([{"kind": "adhkar@17:00", "date": "2026-12-28 17:01"}])
            self.assertEqual(history.slot_key("adhkar"), "adhkar@17:00")
            self.assertTrue(history.published_today("adhkar@17:00", path=self.path))
        finally:
            if old is None:
                os.environ.pop("AV_SLOT_AT", None)
            else:
                os.environ["AV_SLOT_AT"] = old
    def test_original_worker_slot_is_read_from_github_event(self):
        old = os.environ.get("GITHUB_EVENT_PATH")
        old_slot = os.environ.pop("AV_SLOT_AT", None)
        event_path = os.path.join(self.tmp.name, "event.json")
        Path(event_path).write_text(json.dumps({"inputs": {"slot_at": "2026-12-28T15:00:00Z"}}), encoding="utf-8")
        os.environ["GITHUB_EVENT_PATH"] = event_path
        try:
            self.write([{"kind": "adhkar@17:00", "date": "2026-12-28 17:01"}])
            self.assertEqual(history.slot_key("adhkar"), "adhkar@17:00")
            self.assertTrue(history.published_today("adhkar@17:00", path=self.path))
        finally:
            if old is None:
                os.environ.pop("GITHUB_EVENT_PATH", None)
            else:
                os.environ["GITHUB_EVENT_PATH"] = old
            if old_slot is not None:
                os.environ["AV_SLOT_AT"] = old_slot
    def test_kind_survives_history_add(self):
        job = {"kind": "quotes@07:30", "title": "t", "topic": "t", "hist_id": 7}
        self.assertTrue(history.add(job, build_desc_fn=lambda j, p=None: "d",
                                    custom={}, path=self.path))
        self.assertEqual(history.load(self.path)[0]["kind"], "quotes@07:30")

    def test_slot_key_rounds_down_to_half_hour(self):
        stamp = time.struct_time((2026, 12, 26, 17, 44, 0, 5, 360, -1))
        self.assertEqual(history.slot_key("adhkar", stamp), "adhkar@17:30")
        stamp = time.struct_time((2026, 12, 26, 8, 17, 0, 5, 360, -1))
        self.assertEqual(history.slot_key("video", stamp), "video@08:00")


if __name__ == "__main__":
    unittest.main(verbosity=2)
