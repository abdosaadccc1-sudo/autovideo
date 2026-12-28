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

    def test_corrupt_existing_history_raises_and_fails_the_workflow(self):
        Path(self.path).write_text("{broken json", encoding="utf-8")
        with self.assertRaises(history.HistoryUnreadableError):
            history.published_today("adhkar@05:30", path=self.path)

    def _set_event_inputs(self, inputs):
        event_path = os.path.join(self.tmp.name, "event.json")
        Path(event_path).write_text(json.dumps({"inputs": inputs}), encoding="utf-8")
        self._old_event_path = os.environ.get("GITHUB_EVENT_PATH")
        os.environ["GITHUB_EVENT_PATH"] = event_path

    def _restore_event_inputs(self):
        if getattr(self, "_old_event_path", None) is None:
            os.environ.pop("GITHUB_EVENT_PATH", None)
        else:
            os.environ["GITHUB_EVENT_PATH"] = self._old_event_path

    def test_original_slot_identity_survives_runner_delay(self):
        self._set_event_inputs({"slot_at": "2026-12-28T13:00:00Z"})
        try:
            # حتى لو بدأ الـrunner بعد 31 دقيقة، المفتاح يفضل 15:00 القاهرة.
            self.assertEqual(history.slot_key("verse"),
                             "verse@2026-12-28T15:00")
        finally:
            self._restore_event_inputs()

    def test_original_slot_identity_survives_utc_midnight_crossing(self):
        self._set_event_inputs({"slot_at": "2026-12-28T22:30:00Z"})
        try:
            # 22:30Z = 00:30 في اليوم التالي بالقاهرة، مستقل عن تاريخ الـrunner.
            self.assertEqual(history.slot_key("adhkar"),
                             "adhkar@2026-12-29T00:30")
        finally:
            self._restore_event_inputs()

    def test_main_publish_at_is_used_when_slot_at_is_absent(self):
        self._set_event_inputs({"publish_at": "2026-12-28 08:30"})
        try:
            self.assertEqual(history.slot_key("video"),
                             "video@2026-12-28T08:30")
        finally:
            self._restore_event_inputs()

    def test_slot_timestamp_uses_cairo_summer_time(self):
        self._set_event_inputs({"slot_at": "2027-07-01T14:00:00Z"})
        try:
            # يوليو: القاهرة UTC+3، فيظل موعد 17:00 محليًا.
            self.assertEqual(history.slot_key("adhkar"),
                             "adhkar@2027-07-01T17:00")
        finally:
            self._restore_event_inputs()

    def test_canonical_slot_matches_legacy_utc_runner_record(self):
        # 17:00 القاهرة في ديسمبر = 15:00 UTC على الـrunner القديم.
        self.write([{"kind": "adhkar@15:00", "date": "2026-12-28 15:01"}])
        self.assertTrue(history.published_today(
            "adhkar@2026-12-28T17:00", path=self.path))

    def test_midnight_cairo_slot_matches_previous_utc_day_legacy_record(self):
        # 00:30 القاهرة يوم 29 ديسمبر = 22:30 UTC يوم 28 ديسمبر.
        self.write([{"kind": "adhkar@22:30", "date": "2026-12-28 22:30"}])
        self.assertTrue(history.published_today(
            "adhkar@2026-12-29T00:30", path=self.path))

    def test_canonical_slot_matches_legacy_record_for_same_cairo_day(self):
        self.write([{"kind": "adhkar@17:00", "date": "2026-12-28 15:01"}])
        self.assertTrue(history.published_today(
            "adhkar@2026-12-28T17:00", path=self.path))

    def test_canonical_slot_does_not_match_legacy_record_from_another_day(self):
        self.write([{"kind": "adhkar@17:00", "date": "2026-12-27 15:01"}])
        self.assertFalse(history.published_today(
            "adhkar@2026-12-28T17:00", path=self.path))

    def test_nothing_published_today_is_false(self):
        self.write([])
        self.assertFalse(history.published_today("adhkar@05:30", path=self.path))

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
