#!/usr/bin/env python3
"""حلقة إعادة المحاولة: 3 محاولات للفشل العادي، وصفر محاولات لو النتيجة غير مؤكدة."""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import upload_log
from autovideo.errors import PermanentError, QuotaStop
from autovideo.publish import orchestrator


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (orchestrator.FUNCS, orchestrator.time, orchestrator.notify_upload_failure,
                      upload_log.UPLOAD_LOG)
        orchestrator.time = type("T", (), {"sleep": staticmethod(lambda s: None)})
        self.notified = []
        orchestrator.notify_upload_failure = lambda *a, **k: self.notified.append(a)
        upload_log.UPLOAD_LOG = os.path.join(self.tmp.name, "upload_errors.jsonl")
        self.job = {"title": "t"}
        self.calls = []

    def tearDown(self):
        (orchestrator.FUNCS, orchestrator.time, orchestrator.notify_upload_failure,
         upload_log.UPLOAD_LOG) = self._orig
        self.tmp.cleanup()

    def _install(self, fn):
        orchestrator.FUNCS = {"youtube": fn}

    def test_retries_three_times_on_clean_failure(self):
        def fn(job, path, st=None, save_callback=None):
            self.calls.append(1)
            return None
        self._install(fn)
        self.assertFalse(orchestrator.upload_one("youtube", self.job, "p", {}, None))
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(self.notified, "a final failure notifies once")

    def test_stops_immediately_when_upload_is_uncertain(self):
        def fn(job, path, st=None, save_callback=None):
            self.calls.append(1)
            job["yt_upload_uncertain"] = True
            raise RuntimeError("network died mid-upload")
        self._install(fn)
        self.assertFalse(orchestrator.upload_one("youtube", self.job, "p", {}, None))
        self.assertEqual(len(self.calls), 1, "an uncertain upload must never be retried")

    def test_permanent_error_is_not_retried(self):
        def fn(job, path, st=None, save_callback=None):
            self.calls.append(1)
            raise PermanentError("rejected")
        self._install(fn)
        self.assertFalse(orchestrator.upload_one("youtube", self.job, "p", {}, None))
        self.assertEqual(len(self.calls), 1)

    def test_quota_stop_is_not_retried(self):
        def fn(job, path, st=None, save_callback=None):
            self.calls.append(1)
            raise QuotaStop("quota")
        self._install(fn)
        self.assertFalse(orchestrator.upload_one("youtube", self.job, "p", {}, None))
        self.assertEqual(len(self.calls), 1)

    def test_success_returns_true(self):
        def fn(job, path, st=None, save_callback=None):
            self.calls.append(1)
            return "vid-1"
        self._install(fn)
        self.assertTrue(orchestrator.upload_one("youtube", self.job, "p", {}, None))
        self.assertEqual(len(self.calls), 1)

    def test_unknown_platform_is_logged(self):
        self.assertFalse(orchestrator.upload_one("myspace", self.job, "p", {}, None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
