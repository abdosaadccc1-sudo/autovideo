#!/usr/bin/env python3
"""تيك توك: كود الخروج 75 معناه "غير مؤكد" فمفيش إعادة محاولة،
وأي كود تاني معناه رفض نهائي، و0 معناه تم."""
import os
import tempfile
import types
import unittest

import helpers  # noqa: F401

from autovideo import upload_log
from autovideo.errors import PermanentError
from autovideo.publish import tiktok as ttk


class TikTokWrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (ttk.subprocess, ttk.BASE, ttk.notify_upload_failure, upload_log.UPLOAD_LOG)
        self.notified = []
        ttk.notify_upload_failure = lambda *a, **k: self.notified.append(a)
        ttk.BASE = self.tmp.name
        upload_log.UPLOAD_LOG = os.path.join(self.tmp.name, "upload_errors.jsonl")

    def tearDown(self):
        (ttk.subprocess, ttk.BASE, ttk.notify_upload_failure, upload_log.UPLOAD_LOG) = self._orig
        self.tmp.cleanup()

    def run_with_rc(self, rc):
        ttk.subprocess = types.SimpleNamespace(
            run=lambda *a, **k: types.SimpleNamespace(returncode=rc))
        job = {"title": "Mock title"}
        saved = []
        raised = None
        try:
            ttk.upload_tiktok(job, "fake-video.mp4", {}, saved.append,
                              build_desc_fn=lambda j, p=None: "d")
        except PermanentError:
            raised = True
        return job, saved, raised

    def test_rc_zero_marks_done_and_clears_flag(self):
        job, saved, raised = self.run_with_rc(0)
        self.assertTrue(job.get("tiktok_done"))
        self.assertNotIn("tiktok_upload_uncertain", job)
        self.assertIsNone(raised)
        self.assertGreaterEqual(len(saved), 2, "state is saved before and after the subprocess")

    def test_rc_75_is_uncertain_and_raises(self):
        job, saved, raised = self.run_with_rc(75)
        self.assertFalse(job.get("tiktok_done", False))
        self.assertTrue(job.get("tiktok_upload_uncertain"))
        self.assertTrue(raised, "exit 75 must raise PermanentError so nothing retries")

    def test_rc_one_is_a_definite_rejection(self):
        job, saved, raised = self.run_with_rc(1)
        self.assertFalse(job.get("tiktok_done", False))
        self.assertNotIn("tiktok_upload_uncertain", job)
        self.assertIsNone(raised)
        self.assertTrue(self.notified, "a rejection notifies once")

    def test_desc_file_is_written(self):
        self.run_with_rc(0)
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "tiktok_desc.txt")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
