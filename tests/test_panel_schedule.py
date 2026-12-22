#!/usr/bin/env python3
"""panel/schedule.py: جدولة الفيديو والكرون."""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.panel import schedule


class FakeCron:
    def __init__(self, existing=""):
        self.existing = existing
        self.written = None
    def __call__(self, cmd, **kw):
        if cmd == ["crontab", "-l"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=self.existing, stderr="")
        if cmd == ["crontab", "-"]:
            self.written = kw.get("input")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


class SchedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "schedule.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_when_missing(self):
        self.assertEqual(schedule.get_sched(self.path), schedule.DEFAULT_SCHED)

    def test_default_when_file_has_no_days(self):
        Path(self.path).write_text(json.dumps({"x": 1}), encoding="utf-8")
        self.assertEqual(schedule.get_sched(self.path), schedule.DEFAULT_SCHED)

    def test_normalize_clamps_minutes_and_bools(self):
        cfg = schedule.normalize({"days": {"0": {"on": 1, "h": 22, "m": 30, "mins": 999,
                                                "yt": 1, "fb": 0, "tt": None}}})
        d = cfg["days"]["0"]
        self.assertEqual(d["mins"], 60.0)
        self.assertTrue(d["on"])
        self.assertTrue(d["yt"])
        self.assertFalse(d["fb"])
        self.assertFalse(d["tt"])

    def test_normalize_rejects_bad_time(self):
        with self.assertRaises(ValueError):
            schedule.normalize({"days": {"0": {"h": 25, "m": 0}}})
        with self.assertRaises(ValueError):
            schedule.normalize({"days": {"0": {"h": 10, "m": 99}}})

    def test_apply_cron_keeps_other_lines(self):
        cron = FakeCron("MAILTO=me\n0 3 * * 1 /old/run_video.sh\n")
        cfg = schedule.normalize({"days": {"1": {"on": True, "h": 21, "m": 15}}})
        kept = schedule.apply_cron(cfg, cron, base="/proj")
        self.assertIn("MAILTO=me", kept)
        self.assertFalse(any("/old/run_video.sh" in l for l in kept))
        self.assertIn("15 21 * * 1 AV_SCHED=1 /proj/run_video.sh", kept)
        self.assertIn("15 21 * * 1", cron.written)

    def test_set_sched_saves_and_applies(self):
        cron = FakeCron("")
        schedule.set_sched({"days": {"2": {"on": True, "h": 22, "m": 0}}}, cron,
                           path=self.path, base="/p")
        saved = json.loads(Path(self.path).read_text(encoding="utf-8"))
        self.assertTrue(saved["days"]["2"]["on"])
        self.assertIn("run_video.sh", cron.written)


class NextRunTests(unittest.TestCase):
    # الخميس 17 ديسمبر 2026 الساعة 18:00
    NOW = time.mktime((2026, 12, 17, 18, 0, 0, 3, 351, -1))

    def _cfg(self, **days):
        return {"days": days}

    def test_next_slot_today_is_later_today(self):
        cfg = self._cfg(**{"4": {"on": True, "h": 22, "m": 0}})
        ts, d, h, m = schedule.next_run(cfg, self.NOW)
        self.assertEqual((d, h, m), (4, 22, 0))
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)), "2026-12-17 22:00")

    def test_passed_slot_goes_to_next_week(self):
        cfg = self._cfg(**{"4": {"on": True, "h": 10, "m": 0}})
        ts, d, _, _ = schedule.next_run(cfg, self.NOW)
        self.assertEqual(d, 4)
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(ts)), "2026-12-24")

    def test_off_days_are_ignored(self):
        cfg = self._cfg(**{"4": {"on": False, "h": 22, "m": 0},
                           "5": {"on": True, "h": 9, "m": 0}})
        _, d, h, _ = schedule.next_run(cfg, self.NOW)
        self.assertEqual((d, h), (5, 9))

    def test_no_days_on_gives_none(self):
        self.assertIsNone(schedule.next_run(self._cfg(**{"4": {"on": False}}), self.NOW))


class DescribeTests(unittest.TestCase):
    def test_label_and_countdown(self):
        cfg = {"days": {"4": {"on": True, "h": 22, "m": 0}}}
        now = time.mktime((2026, 12, 17, 18, 0, 0, 3, 351, -1))
        cron = FakeCron("0 22 * * 4 AV_SCHED=1 /p/run_video.sh\n")
        res = schedule.describe(cfg, now, cron)
        self.assertEqual(res["cron"], "1")
        self.assertEqual(res["label"], "الخميس 10:00 م")
        self.assertEqual(res["in_secs"], 4 * 3600)
        self.assertEqual(res["days"], ["الخميس"])

    def test_without_cron_line_it_is_not_reported_as_scheduled(self):
        cfg = {"days": {"4": {"on": True, "h": 22, "m": 0}}}
        res = schedule.describe(cfg, time.time(), FakeCron(""))
        self.assertEqual(res["cron"], "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
