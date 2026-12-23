#!/usr/bin/env python3
"""pipeline/pace.py: سرعة القراءة المقاسة، الوسيط، وأولوية الإعدادات."""
import json
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import pace


class PaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self, oldest_first):
        for v in oldest_first:
            pace.record(v, base=self.base)

    def test_no_measurements_falls_back_to_the_config_default(self):
        wpm, source, rows = pace.resolve({}, base=self.base)
        self.assertEqual((wpm, source), (100.0, "default"))
        self.assertEqual(rows, [])

    def test_a_stored_pace_is_used_on_the_next_run(self):
        pace.record(93.0, base=self.base)
        cfg = {}
        wpm = pace.apply(cfg, base=self.base, log=lambda m: None)
        self.assertEqual(wpm, 93.0)
        self.assertEqual(cfg["voice_wpm"], 93.0, "بتتكتب في الإعدادات لكل المراحل")

    def test_the_median_of_five_runs_is_used(self):
        self._seed([92.6, 93.0, 96.0, 98.6, 109.0])
        wpm, source, rows = pace.resolve({}, base=self.base)
        self.assertEqual(source, "median")
        self.assertEqual(wpm, 96.0)
        self.assertEqual(len(rows), 5)

    def test_one_odd_run_cannot_move_the_estimate(self):
        self._seed([93.0, 96.0, 99.0, 109.0])
        before = pace.median_wpm(base=self.base)
        pace.record(50.0, base=self.base)
        after = pace.median_wpm(base=self.base)
        self.assertEqual(before, 97.5)
        self.assertLess(abs(after - before), 5.0, "تشغيل غريب واحد مايحركش الوسيط")

    def test_explicit_config_wins_over_the_stored_pace(self):
        self._seed([93.0, 96.0])
        cfg = {"voice_wpm": 99}
        wpm, source, _ = pace.resolve(cfg, base=self.base)
        self.assertEqual((wpm, source), (99.0, "config"))
        pace.apply(cfg, base=self.base, log=lambda m: None)
        self.assertEqual(cfg["voice_wpm"], 99, "القيمة المثبتة ماتتغيرش")

    def test_applying_twice_does_not_turn_the_median_into_a_pin(self):
        self._seed([93.0, 96.0])
        cfg = {}
        pace.apply(cfg, base=self.base, log=lambda m: None)
        wpm, source, _ = pace.resolve(cfg, base=self.base)
        self.assertEqual(source, "median")

    def test_each_run_is_stored_with_its_date(self):
        pace.record(95.5, base=self.base, when="2026-12-23T06:00:00")
        with open(pace.history_path(self.base), encoding="utf-8") as f:
            rows = json.load(f)
        self.assertEqual(rows[0], {"wpm": 95.5, "date": "2026-12-23T06:00:00"})

    def test_the_log_line_names_the_source(self):
        lines = []
        pace.apply({}, base=self.base, log=lines.append)
        self.assertIn("no measured pace yet", lines[0])
        self._seed([93.0, 96.0, 99.0])
        lines.clear()
        pace.apply({}, base=self.base, log=lines.append)
        self.assertIn("median of last 3 runs: 99, 96, 93", lines[0])
        lines.clear()
        pace.apply({"voice_wpm": 99}, base=self.base, log=lines.append)
        self.assertIn("config voice_wpm pins it", lines[0])
