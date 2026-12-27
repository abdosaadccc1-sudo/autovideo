#!/usr/bin/env python3
"""المعاد في مكان واحد: الملفات القديمة لازم تطابق config/schedules.json."""
import unittest

import helpers  # noqa: F401

from autovideo import schedules


class SingleSourceTests(unittest.TestCase):
    def test_no_legacy_file_drifts_from_the_source(self):
        self.assertEqual(schedules.drift(), [], "ملف معاد قديم اختلف عن المصدر")

    def test_the_times_did_not_change_in_the_move(self):
        # الأوقات دي اتغيّرت عمدًا لما وحّدنا الجدول مع worker.js (05:30/17:00/22:00).
        adhkar = schedules.slots("adhkar")["days"]["0"]
        self.assertEqual([s["t"] for s in adhkar], ["05:30", "17:00", "22:00"])
        self.assertEqual(schedules.slots("quotes")["days"]["0"]["h"], 10)
        self.assertEqual(schedules.slots("quran")["days"]["0"]["h"], 18)
        self.assertEqual(schedules.slots("video")["days"]["0"]["h"], 22)
        self.assertEqual(schedules.slots("video")["days"]["0"]["m"], 30)

    def test_every_legacy_file_is_covered(self):
        self.assertEqual(sorted(schedules.legacy_paths()),
                         ["adhkar", "quotes", "quran", "video"])

    def test_legacy_shape_matches_the_old_readers(self):
        quran = schedules.legacy_json("quran")
        self.assertIn("surah", quran)
        self.assertEqual(set(quran["days"]["0"]),
                         {"on", "h", "m", "mins", "save", "fb", "yt", "tt"})
        video = schedules.legacy_json("video")
        self.assertEqual(set(video["days"]["0"]), {"on", "h", "m", "mins", "yt", "fb", "tt"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
