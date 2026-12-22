#!/usr/bin/env python3
"""panel/stages.py: المراحل والمشاكل من اللوج."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.panel import stages

LOG = """--- NEW JOB 2026-12-17 18:00:00 ---
2026-12-17 18:00:01 بدء مهمة جديدة
2026-12-17 18:00:02 == STAGE: new_job
2026-12-17 18:00:10 == STAGE DONE: new_job (8s)
2026-12-17 18:00:11 == مرحلة الصورة للمشهد 1/3
2026-12-17 18:00:20 == تمت مرحلة الصورة للمشهد 1/3 (9s)
2026-12-17 18:00:21 Error validating access token
"""


class StagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "panel.log")
        self.custom = os.path.join(self.tmp.name, "custom_settings.json")
        Path(self.log).write_text(LOG, encoding="utf-8")
        Path(self.custom).write_text(json.dumps({"scenes": 3, "upload_yt": True}),
                                     encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_stage_list_and_progress(self):
        r = stages.get_stages(self.log, self.custom, alive=True, rc=None)
        names = [s["name"] for s in r["stages"]]
        self.assertIn("كتابة السيناريو ومراجعة الحقائق", names)
        self.assertIn("توليد صورة المشهد 1", names)
        self.assertEqual(r["stages"][0]["state"], "done")
        self.assertTrue(0 < r["percent"] < 100)
        self.assertTrue(r["alive"])
        self.assertEqual(r["scenes_total"], 3)
        self.assertEqual(r["scene"], 1)

    def test_error_line_becomes_a_problem(self):
        r = stages.get_stages(self.log, self.custom, alive=False, rc=1)
        self.assertIn("توكن فيسبوك", r["problem"])

    def test_stopped_log_is_ignored(self):
        Path(self.log).write_text(LOG + "\n--- STOPPED ---\n", encoding="utf-8")
        r = stages.get_stages(self.log, self.custom, alive=False, rc=None)
        self.assertEqual(r["stages"][0]["state"], "waiting")

    def test_missing_log_is_empty_not_a_crash(self):
        r = stages.get_stages(os.path.join(self.tmp.name, "nope.log"), self.custom,
                              alive=False, rc=None)
        self.assertIn("stages", r)
        self.assertEqual(r["percent"], 0)

    def test_scan_problems_groups_and_sorts(self):
        text = ("2026-12-17 18:00:01 quotaExceeded\n"
                "2026-12-17 18:00:02 quotaExceeded\n"
                "2026-12-17 18:00:03 ConnectionError refused\n")
        items = stages.scan_problems(text)
        self.assertEqual(items[0]["sev"], "err")
        quota = [x for x in items if "حصة" in x["msg"] or "الحصة" in x["msg"]]
        self.assertTrue(quota)

    def test_classify_skips_timestamp(self):
        m, h, s = stages.classify("2026-12-17 18:00:01 Traceback (most recent call last)")
        self.assertEqual(s, "err")


if __name__ == "__main__":
    unittest.main(verbosity=2)
