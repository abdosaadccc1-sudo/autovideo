#!/usr/bin/env python3
"""quran/auto.py: التقدّم في الجدولة."""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.quran import auto, pick, schedule

THURSDAY = time.struct_time((2026, 12, 17, 18, 0, 0, 3, 351, 0))  # weekday()=4


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = os.path.join(self.tmp.name, "quran_schedule.json")
        self.hist = os.path.join(self.tmp.name, "quran_history.json")
        self._orig = (auto.LOCK_FILE, auto.pick.HIST)
        auto.LOCK_FILE = os.path.join(self.tmp.name, ".quran_lock")
        auto.pick.HIST = self.hist

    def tearDown(self):
        auto.LOCK_FILE, auto.pick.HIST = self._orig
        self.tmp.cleanup()

    def _write(self, **kw):
        base = {"surah": 2, "ayah": 1, "count": 3, "reciter": "mp3q:1",
                "mins": 0, "random": False}
        base.update(kw)
        Path(self.cfg).write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")

    def _runner(self, code=0):
        def run(cmd, **kw):
            self.last_cmd = cmd
            return subprocess.CompletedProcess(cmd, code)
        return run

    def test_count_mode_advances(self):
        self._write()
        rc = auto.main(self.cfg, runner=self._runner(), log=lambda m: None, env={})
        self.assertEqual(rc, 0)
        cfg = json.load(open(self.cfg))
        self.assertEqual((cfg["surah"], cfg["ayah"]), (2, 4))
        self.assertIn("autovideo.quran.video", self.last_cmd)

    def test_failure_keeps_position(self):
        self._write()
        rc = auto.main(self.cfg, runner=self._runner(1), log=lambda m: None, env={})
        self.assertEqual(rc, 1)
        cfg = json.load(open(self.cfg))
        self.assertEqual((cfg["surah"], cfg["ayah"]), (2, 1))

    def test_platform_flags_come_from_the_day(self):
        self._write(days={"4": {"fb": True, "yt": True}})
        auto.main(self.cfg, runner=self._runner(), log=lambda m: None, env={},
                  now=THURSDAY)
        self.assertIn("--fb", self.last_cmd)
        self.assertIn("--yt", self.last_cmd)
        self.assertNotIn("--tt", self.last_cmd)

    def test_slot_env_forces_all_platforms_and_no_save(self):
        self._write(days={"4": {"fb": True}})
        with mock.patch.object(pick, "range_for", lambda rec, s, a, target: (a, target)):
            auto.main(self.cfg, runner=self._runner(), log=lambda m: None,
                      env={"AV_QSLOT": "x"}, now=THURSDAY)
        for flag in ("--fb", "--yt", "--tt", "--ig", "--note", "--nosave"):
            self.assertIn(flag, self.last_cmd)

    def test_old_reciter_is_rejected(self):
        self._write(reciter="Husary_128kbps")
        with self.assertRaises(ValueError):
            auto.main(self.cfg, runner=self._runner(), log=lambda m: None, env={})

    def test_random_mode_keeps_position_and_records_history(self):
        self._write(random=True, surah=5, ayah=3)
        with mock.patch.object(auto.pick, "random_pick",
                               lambda mins: (9, 1, 4, "mp3q:7")):
            rc = auto.main(self.cfg, runner=self._runner(), log=lambda m: None, env={})
        self.assertEqual(rc, 0)
        cfg = json.load(open(self.cfg))
        self.assertEqual((cfg["surah"], cfg["ayah"]), (5, 3))
        h = json.load(open(self.hist))
        self.assertEqual(h[0]["surah"], 9)
        self.assertEqual(h[0]["to"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
