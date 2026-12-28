#!/usr/bin/env python3
"""history.json: معرّف ثابت، مفيش تكرار، والملف التالف مايتعاملش كفاضي."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "history.json")

    def tearDown(self):
        self.tmp.cleanup()

    def job(self):
        return {
            "topic": "test topic",
            "title": "test title",
            "description": "desc",
            "video_id": "video123",
            "hist_id": 12345,
            "history_pending": True,
            "scenes": [{"narration": "test"}],
        }

    def add(self, job):
        return history.add(job, build_desc_fn=lambda j, p=None: "desc", custom={},
                           path=self.path)

    def test_explicit_scheduler_slot_key_survives_delayed_workflow_start(self):
        with mock.patch.dict(os.environ, {"AV_SLOT_KEY": "adhkar@05:30"}):
            self.assertEqual(history.slot_key("adhkar"), "adhkar@05:30")
            self.assertNotEqual(history.slot_key("quotes"), "adhkar@05:30")

    def test_history_save_success(self):
        job = self.job()
        self.assertTrue(self.add(job))
        data = history.load(self.path)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 12345)
        self.assertFalse(job["history_pending"])

    def test_retry_same_id_does_not_duplicate(self):
        job = self.job()
        self.assertTrue(self.add(job))
        self.assertTrue(self.add(job))
        self.assertEqual(len(history.load(self.path)), 1)

    def test_record_keeps_ids_and_want(self):
        job = self.job()
        job["fb_video_id"] = "fb1"
        job["required_uploads"] = {"yt": True, "fb": True, "ig": False}
        self.assertTrue(self.add(job))
        rec = history.load(self.path)[0]
        self.assertEqual(rec["yt"], "video123")
        self.assertEqual(rec["fb"], "fb1")
        self.assertEqual(rec["want"], {"yt": True, "fb": True, "tt": False, "ig": False})
        self.assertIn("instagram", rec["platform_copy"])

    def test_corrupt_history_is_not_treated_as_empty(self):
        Path(self.path).write_text("{broken", encoding="utf-8")
        job = self.job()
        self.assertFalse(self.add(job))
        self.assertEqual(Path(self.path).read_text(encoding="utf-8"), "{broken")
        self.assertTrue(job["history_pending"])

    def test_write_failure_keeps_pending_flag(self):
        self.path = os.path.join(self.tmp.name, "missing", "history.json")
        job = self.job()
        self.assertFalse(self.add(job))
        self.assertTrue(job["history_pending"])

    def test_recent_topics_skips_quran(self):
        data = [{"topic": "سورة الكهف"}, {"topic": "القرآن الكريم"}, {"topic": "موضوع عادي"}]
        Path(self.path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        orig = history.HIST_FILE
        history.HIST_FILE = self.path
        try:
            self.assertEqual(history.recent_topics(), ["موضوع عادي"])
        finally:
            history.HIST_FILE = orig


if __name__ == "__main__":
    unittest.main(verbosity=2)
