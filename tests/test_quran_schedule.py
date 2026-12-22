#!/usr/bin/env python3
"""quran/schedule.py: عدد الآيات وموضع الدور."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.quran import schedule


class AyatTests(unittest.TestCase):
    def test_114_surahs_and_totals(self):
        self.assertEqual(len(schedule.AYAT), 114)
        self.assertEqual(schedule.AYAT[0], 7)
        self.assertEqual(schedule.AYAT[1], 286)
        self.assertEqual(schedule.AYAT[-1], 6)
        self.assertEqual(sum(schedule.AYAT), 6236)

    def test_next_position_inside_surah(self):
        self.assertEqual(schedule.next_position(2, 1, 5), (1, 5, 2, 6))

    def test_next_position_crosses_to_next_surah(self):
        self.assertEqual(schedule.next_position(1, 1, 7), (1, 7, 2, 1))

    def test_last_surah_wraps_to_the_first(self):
        self.assertEqual(schedule.next_position(114, 1, 6), (1, 6, 1, 1))

    def test_bad_ayah_starts_at_one(self):
        self.assertEqual(schedule.next_position(2, 999, 3), (1, 3, 2, 4))


class CfgTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "quran_schedule.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip(self):
        schedule.save({"surah": 2, "ayah": 5}, self.path)
        self.assertEqual(schedule.load(self.path), {"surah": 2, "ayah": 5})

    def test_day_minutes_win_over_default(self):
        cfg = {"mins": 3, "days": {"1": {"mins": 5}}}
        self.assertEqual(schedule.slot_minutes(cfg, 1), 5.0)
        self.assertEqual(schedule.slot_minutes(cfg, 2), 3.0)
        self.assertEqual(schedule.slot_minutes(cfg, 2, slot_env="x"), 2.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
