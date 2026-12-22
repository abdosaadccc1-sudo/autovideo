#!/usr/bin/env python3
"""adhkar/library.py: النصوص، التصنيفات، والجدول."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.adhkar import library

DATA = [
    {"category": "أذكار الصباح", "audio": "/audio/sabah.mp3",
     "array": [{"id": 1, "text": "ذكر أول", "count": 3},
               {"id": 2, "text": "ذكر تاني"}]},
    {"category": "أذكار النوم", "audio": "", "array": [{"id": 3, "text": "ذكر تالت"}]},
]


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = os.path.join(self.tmp.name, "adhkar_raw_1.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self._orig = (library.RAW_FILE, library.SCHED_FILE)
        library.RAW_FILE = self.raw
        library.SCHED_FILE = os.path.join(self.tmp.name, "adhkar_schedule.json")

    def tearDown(self):
        library.RAW_FILE, library.SCHED_FILE = self._orig
        self.tmp.cleanup()

    def test_cats_and_counts(self):
        c = library.cats()
        self.assertEqual([x["n"] for x in c], ["أذكار الصباح", "أذكار النوم"])
        self.assertEqual([x["count"] for x in c], [2, 1])

    def test_load_has_schedule_and_cats(self):
        d = library.load()
        self.assertIn("sched", d)
        self.assertEqual(d["sched"], library.DEFAULT_SCHED)
        self.assertEqual(d["cats"][0]["audio"], "/audio/sabah.mp3")

    def test_items_keep_count_when_present(self):
        items = library.items(0)["items"]
        self.assertEqual(items[0], {"id": 1, "text": "ذكر أول", "count": 3})
        self.assertEqual(items[1], {"id": 2, "text": "ذكر تاني"})

    def test_bad_category_is_an_error_not_a_crash(self):
        self.assertEqual(library.items("x")["error"], "bad cat")
        self.assertEqual(library.items(99)["error"], "out of range")

    def test_category_name(self):
        self.assertEqual(library.category_name(1), "أذكار النوم")
        self.assertIsNone(library.category_name(9))

    def test_schedule_round_trip(self):
        s = {"days": {"0": {"fb": True}}, "fb": False, "save": True}
        library.save_sched(s)
        self.assertEqual(library.sched(), s)

    def test_handle_routes(self):
        self.assertIn("cats", library.handle("/api/adhkar_get"))
        self.assertEqual(library.handle("/api/adhkar_items?cat=1")["items"][0]["id"], 3)
        self.assertEqual(library.handle("/api/adhkar_items")["error"], "missing cat")
        self.assertTrue(library.handle("/api/adhkar_set", {"days": {}})["ok"])
        self.assertEqual(library.handle("/api/nope")["error"], "unknown")

    def test_audio_bytes_without_path_is_none(self):
        self.assertIsNone(library.audio_bytes(1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
