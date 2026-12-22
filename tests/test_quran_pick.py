#!/usr/bin/env python3
"""quran/pick.py: اختيار المقطع العشوائي."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.quran import pick


def recs():
    return [{"id": 1, "reciter": "قارئ مسموح", "rewaya": "حفص عن عاصم",
             "server": "https://s/", "surahs": list(range(1, 115))},
            {"id": 2, "reciter": "قارئ تاني", "rewaya": "ورش", "server": "https://s2/",
             "surahs": [1]}]


class HistTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = os.path.join(self.tmp.name, "quran_history.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_history_is_empty(self):
        self.assertEqual(pick.load_hist(self.h), [])

    def test_add_and_used(self):
        pick.add_hist(2, 5, 8, "mp3q:1", self.h)
        h = pick.load_hist(self.h)
        self.assertEqual(len(h), 1)
        self.assertTrue(pick.used(h, 2, 6, 7))
        self.assertTrue(pick.used(h, 2, 1, 5))
        self.assertFalse(pick.used(h, 2, 9, 12))
        self.assertFalse(pick.used(h, 3, 1, 5))


class RangeTests(unittest.TestCase):
    def test_everyayah_fallback_is_nine_seconds(self):
        with mock.patch.object(pick, "ayah_secs", lambda rec, s, a: 9.0):
            end, secs = pick.range_for("Husary_128kbps", 1, 1, 20)
        self.assertEqual(end, 3)
        self.assertEqual(secs, 27.0)

    def test_stops_at_surah_end(self):
        with mock.patch.object(pick, "ayah_secs", lambda rec, s, a: 100.0):
            end, secs = pick.range_for("X_128kbps", 1, 1, 1000)
        self.assertEqual(end, 7)

    def test_mp3quran_timing_used(self):
        timing = {1: (0.0, 4.0), 2: (4.0, 9.0), 3: (9.0, 10.0)}
        with mock.patch.object(pick.mp3quran, "resolve", lambda sel: {"id": 7}), \
             mock.patch.object(pick.mp3quran, "get_timing", lambda rid, s: timing):
            end, secs = pick.range_for("mp3q:7", 1, 1, 8)
        self.assertEqual(end, 2)
        self.assertEqual(secs, 9.0)

    def test_missing_ayah_timing_raises(self):
        with mock.patch.object(pick.mp3quran, "resolve", lambda sel: {"id": 7}), \
             mock.patch.object(pick.mp3quran, "get_timing", lambda rid, s: {}):
            with self.assertRaises(ValueError):
                pick.range_for("mp3q:7", 1, 1, 8)


class AiTests(unittest.TestCase):
    class R:
        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"choice": 2}'}]}}]}

    class H:
        def post(self, *a, **k):
            return AiTests.R()

    def test_ai_choice_picks_the_number(self):
        with mock.patch.object(pick, "_ayah_text", lambda s, a, opener=None: "نص"):
            out = pick.ai_choose([(1, 1), (2, 2)], {"gemini_key": "k"}, self.H(),
                                 log=lambda m: None)
        self.assertEqual(out, (2, 2))

    def test_ai_failure_falls_back_to_first(self):
        class Bad:
            def post(self, *a, **k):
                raise RuntimeError("no")
        with mock.patch.object(pick, "_ayah_text", lambda s, a, opener=None: "نص"):
            out = pick.ai_choose([(1, 1), (2, 2)], {"gemini_key": "k"}, Bad(),
                                 log=lambda m: None)
        self.assertEqual(out, (1, 1))


class RandomPickTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = os.path.join(self.tmp.name, "quran_history.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _range(self):
        return mock.patch.object(pick, "range_for", lambda rec, s, a, target: (a + 1, target))

    def test_picks_a_valid_range(self):
      with self._range():
        out = pick.random_pick(1, self.h, recs_fn=recs,
                               pick_fn=lambda c: c[0],
                               policy_allowed=lambda n: True,
                               validate_fn=lambda rec, s, a, b: None,
                               log=lambda m: None)
        s, a, b, rec = out
        self.assertTrue(1 <= s <= 114)
        self.assertGreaterEqual(b, a)
        self.assertTrue(rec.startswith("mp3q:"))

    def test_no_allowed_reciter_raises(self):
        with self.assertRaises(RuntimeError):
            pick.random_pick(1, self.h, recs_fn=recs, pick_fn=lambda c: c[0],
                             policy_allowed=lambda n: False,
                             validate_fn=lambda *a: None, log=lambda m: None)

    def test_skips_used_ayat(self):
        Path(self.h).write_text(json.dumps([{"surah": 1, "from": 1, "to": 7,
                                             "reciter": "mp3q:1"}]), encoding="utf-8")
        with self._range():
            s, a, b, rec = pick.random_pick(1, self.h, recs_fn=recs,
                                            pick_fn=lambda c: c[0],
                                            policy_allowed=lambda n: True,
                                            validate_fn=lambda *a: None,
                                            log=lambda m: None)
        self.assertNotEqual(s, 1, "surah 1 is fully used and must be skipped")

    def test_bad_validation_tries_next_spot(self):
        calls = []
        def validate(rec, s, a, b):
            calls.append((s, a))
            raise ValueError("bad")
        with self._range(), self.assertRaises(RuntimeError):
            pick.random_pick(1, self.h, recs_fn=recs, pick_fn=lambda c: c[0],
                             policy_allowed=lambda n: True, validate_fn=validate,
                             log=lambda m: None)
        self.assertGreaterEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
