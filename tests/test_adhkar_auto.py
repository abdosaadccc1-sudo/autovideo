#!/usr/bin/env python3
"""adhkar/auto.py: الأرقام، الجدول، والتنفيذ."""
import datetime
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.adhkar import auto, library

DATA = [{"category": "أذكار الصباح", "audio": "/a.mp3",
         "array": [{"id": 1, "text": "ذكر 1"}, {"id": 2, "text": "ذكر 2"}]},
        {"category": "أذكار المساء", "audio": "/b.mp3",
         "array": [{"id": 11, "text": "ذكر 11"}, {"id": 12, "text": "ذكر 12"},
                   {"id": 13, "text": "ذكر 13"}, {"id": 14, "text": "ذكر 14"}]}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.raw = os.path.join(d, "adhkar_raw_1.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self.sched = os.path.join(d, "adhkar_schedule.json")
        Path(self.sched).write_text(json.dumps({"days": {}, "fb": False, "save": True}),
                                    encoding="utf-8")
        self.state = os.path.join(d, ".adhkar_state.json")
        self.out = os.path.join(d, "Adhkar")
        os.makedirs(self.out, exist_ok=True)
        self._orig = (library.RAW_FILE, library.SCHED_FILE, auto.STATE_FILE,
                      auto.LEDGER_FILE, auto.LOG_FILE, auto.OUT_DIR, auto.LOCK_FILE)
        library.RAW_FILE = self.raw
        library.SCHED_FILE = self.sched
        auto.STATE_FILE = self.state
        auto.LEDGER_FILE = os.path.join(d, "adhkar_done.json")
        auto.LOG_FILE = os.path.join(d, "adhkar.log")
        auto.OUT_DIR = self.out
        auto.LOCK_FILE = os.path.join(d, ".adhkar_lock")

    def tearDown(self):
        (library.RAW_FILE, library.SCHED_FILE, auto.STATE_FILE,
         auto.LEDGER_FILE, auto.LOG_FILE, auto.OUT_DIR, auto.LOCK_FILE) = self._orig
        self.tmp.cleanup()


class IdsTests(Base):
    def test_first_run_starts_at_beginning(self):
        ids, last = auto.get_next_dhikr_ids(3, self.raw, self.state)
        self.assertEqual(ids, ["11", "12", "13"])
        self.assertEqual(last, "13")

    def test_continues_after_last_and_wraps(self):
        auto.save_state("13", self.state)
        ids, last = auto.get_next_dhikr_ids(3, self.raw, self.state)
        self.assertEqual(ids, ["14", "11", "12"])
        self.assertEqual(last, "12")

    def test_unknown_last_id_starts_over(self):
        auto.save_state("999", self.state)
        ids, _ = auto.get_next_dhikr_ids(2, self.raw, self.state)
        self.assertEqual(ids, ["11", "12"])

    def test_save_state_round_trip(self):
        auto.save_state(14, self.state)
        self.assertEqual(json.load(open(self.state))["last_id"], "14")


class CategoryTests(Base):
    def test_real_category_name(self):
        self.assertEqual(auto.category_name(0, self.raw), "أذكار الصباح")

    def test_bad_index_falls_back(self):
        self.assertEqual(auto.category_name(99, self.raw), "أذكار")


class DueSlotTests(unittest.TestCase):
    now = datetime.datetime(2026, 12, 17, 18, 30)   # الخميس = 3

    def _sched(self, slots):
        return {"days": {"3": slots}, "fb": False, "save": True}

    def test_slot_inside_window(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True}])
        self.assertEqual(len(auto.due_slots(s, self.now, {})), 1)

    def test_slot_too_old_is_skipped(self):
        s = self._sched([{"t": "17:00", "c": "1", "on": True}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_future_slot_is_skipped(self):
        s = self._sched([{"t": "19:00", "c": "1", "on": True}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_off_slot_is_skipped(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": False}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_already_done_is_skipped(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True}])
        done = {"2026-12-17|18:15|1": {"status": "success"}}
        self.assertEqual(auto.due_slots(s, self.now, done), [])

    def test_manual_slot_key_includes_id(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True, "id": 12}])
        key, _ = auto.due_slots(s, self.now, {})[0]
        self.assertEqual(key, "2026-12-17|18:15|1|id=12")


class RunTests(Base):
    def setUp(self):
        super().setUp()
        self.calls = []

    def _runner(self, cmd, **kw):
        Path(os.path.join(self.out, "adhkar_20261217_180000.mp4")).write_bytes(b"x" * 20000)
        self.calls.append(("gen", cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def test_youtube_only_when_enabled_and_state_saved(self):
        yt, fb = [], []
        with mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: yt.append(t) or "yt-1"), \
             mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               lambda p, t, d, log=None: fb.append(t) or "fb-1"):
            auto.run(1, fb=True, save=False, dhikr=12, cfg={"upload_youtube": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        self.assertEqual(yt, ["أذكار المساء - الذكر 12"])
        self.assertEqual(fb, [], "fb flag is deliberately ignored")

    def test_facebook_comes_from_config_not_the_flag(self):
        fb = []
        with mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               lambda p, t, d, log=None: fb.append(t) or "fb-1"), \
             mock.patch.object(auto.adhkar_publish, "upload_facebook_story",
                               lambda p, cfg, log=None: True):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_facebook": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        self.assertEqual(fb, ["أذكار المساء - الذكر 12"])

    def test_tiktok_is_only_a_log_line(self):
        lines = []
        with mock.patch.object(auto, "log", lambda m, log_file=None: lines.append(m)):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_tiktok": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        self.assertTrue(any("تيك توك" in l for l in lines))

    def test_three_dhikrs_per_slot(self):
        with mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: "yt"):
            auto.run(1, fb=False, cfg={}, runner=self._runner, out_dir=self.out,
                     raw_path=self.raw, state_path=self.state)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(json.load(open(self.state))["last_id"], "13")


class MainTests(Base):
    def test_due_slot_runs_and_ledger_is_marked(self):
        Path(self.sched).write_text(json.dumps(
            {"days": {"3": [{"t": "18:15", "c": "1", "on": True}]},
             "fb": False, "save": True}), encoding="utf-8")
        ran = []
        with mock.patch.object(auto.notify, "notify", lambda *a, **k: True):
            auto.main(argv=[], now=datetime.datetime(2026, 12, 17, 18, 30),
                      run_fn=lambda *a, **k: ran.append(k))
        self.assertEqual(len(ran), 1)
        done = json.load(open(auto.LEDGER_FILE))
        self.assertEqual(done["2026-12-17|18:15|1"]["status"], "success")

    def test_failure_is_recorded_as_failed(self):
        Path(self.sched).write_text(json.dumps(
            {"days": {"3": [{"t": "18:15", "c": "1", "on": True}]},
             "fb": False, "save": True}), encoding="utf-8")

        def boom(*a, **k):
            raise RuntimeError("ffmpeg died")

        with mock.patch.object(auto.notify, "notify", lambda *a, **k: True):
            auto.main(argv=[], now=datetime.datetime(2026, 12, 17, 18, 30), run_fn=boom)
        done = json.load(open(auto.LEDGER_FILE))
        self.assertEqual(done["2026-12-17|18:15|1"]["status"], "failed")
        self.assertIn("ffmpeg", done["2026-12-17|18:15|1"]["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
