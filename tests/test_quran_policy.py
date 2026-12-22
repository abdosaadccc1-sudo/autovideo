#!/usr/bin/env python3
"""quran/policy.py: قائمة القرّاء المسموحين."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import policy


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "quran_policy.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_run_writes_defaults(self):
        cfg = policy.load(self.path)
        self.assertEqual(cfg["allow"], [])
        self.assertEqual(cfg["block"], policy.DEFAULT_BLOCK)
        self.assertTrue(os.path.exists(self.path))

    def test_famous_reciters_are_blocked_by_default(self):
        self.assertFalse(policy.allowed("محمود خليل الحصري", self.path))
        self.assertFalse(policy.allowed("عبد الباسط عبد الصمد", self.path))
        self.assertTrue(policy.allowed("قارئ غير معروف", self.path))

    def test_allow_list_wins(self):
        Path(self.path).write_text(json.dumps({"allow": ["قارئ معروف"], "block": ["قارئ"]},
                                             ensure_ascii=False), encoding="utf-8")
        self.assertTrue(policy.allowed("قارئ معروف", self.path))
        self.assertFalse(policy.allowed("حد تاني", self.path))

    def test_norm_ignores_hamza_and_tashkeel(self):
        self.assertEqual(policy.norm("أَحْمَد"), policy.norm("احمد"))
        self.assertEqual(policy.norm("عبد الله"), policy.norm("عبدالله"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
