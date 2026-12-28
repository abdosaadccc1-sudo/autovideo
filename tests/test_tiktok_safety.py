#!/usr/bin/env python3
"""تيك توك: كود الخروج 75 معناه "غير مؤكد" فمفيش إعادة محاولة،
وأي كود تاني معناه رفض نهائي. و0 لوحده مش "تم": لازم publish_id،
والمسودة في الإنبوكس مش نشر."""
import os
import tempfile
import types
import unittest

import helpers  # noqa: F401

from autovideo import history, state_commit, upload_log
from autovideo.errors import PermanentError
from autovideo.publish import tiktok as ttk
from autovideo.publish import tiktok_cli as cli


class TikTokStateLabelTests(unittest.TestCase):

    def test_history_distinguishes_uncertain_delivery_from_not_sent(self):
        self.assertEqual(history.tiktok_delivery_status({
            "tiktok_upload_uncertain": True
        }), "uncertain")
        self.assertEqual(history.tiktok_delivery_status({}), "not_sent")
        self.assertEqual(history.tiktok_delivery_status({
            "tiktok_draft_id": "draft_123", "tiktok_upload_uncertain": True
        }), "draft_pending_app_approval")
        self.assertEqual(history.tiktok_delivery_status({
            "tiktok_id": "pub_123", "tiktok_draft_id": "draft_123"
        }), "published")

    def test_inbox_draft_is_not_written_as_a_public_publish(self):
        ids = state_commit.published_ids({"job": {
            "tiktok_done": True,
            "tiktok_draft_id": "draft_123",
        }})
        self.assertIn("tt_draft=draft_123", ids)
        self.assertNotIn("tt=done", ids)

    def test_public_tiktok_id_is_recorded_as_a_publish(self):
        ids = state_commit.published_ids({"job": {
            "tiktok_done": True,
            "tiktok_id": "pub_123",
        }})
        self.assertIn("tt=pub_123", ids)
        self.assertFalse(any(x.startswith("tt_draft=") for x in ids))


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

    def run_with_rc(self, rc, out=""):
        ttk.subprocess = types.SimpleNamespace(
            run=lambda *a, **k: types.SimpleNamespace(returncode=rc, stdout=out,
                                                      stderr=""))
        job = {"title": "Mock title"}
        saved = []
        raised = None
        try:
            ttk.upload_tiktok(job, "fake-video.mp4", {}, saved.append,
                              build_desc_fn=lambda j, p=None: "d")
        except PermanentError:
            raised = True
        return job, saved, raised

    def test_direct_post_records_the_real_publish_id(self):
        os.environ["TIKTOK_DIRECT_POST"] = "1"
        os.environ["TIKTOK_APP_APPROVED"] = "1"
        try:
            job, saved, raised = self.run_with_rc(0, "publish_id: v_pub_123\n")
        finally:
            os.environ.pop("TIKTOK_DIRECT_POST", None)
            os.environ.pop("TIKTOK_APP_APPROVED", None)
        self.assertEqual(job.get("tiktok_id"), "v_pub_123")
        self.assertTrue(job.get("tiktok_done"))
        self.assertNotIn("tiktok_upload_uncertain", job)
        self.assertIsNone(raised)
        self.assertGreaterEqual(len(saved), 2, "state is saved before and after the subprocess")

    def test_cli_direct_post_requires_both_flags(self):
        os.environ.pop("TIKTOK_DIRECT_POST", None)
        os.environ.pop("TIKTOK_APP_APPROVED", None)
        self.assertFalse(cli.direct_post())
        os.environ["TIKTOK_DIRECT_POST"] = "1"
        self.assertFalse(cli.direct_post())
        os.environ["TIKTOK_APP_APPROVED"] = "1"
        self.assertTrue(cli.direct_post())
        os.environ.pop("TIKTOK_DIRECT_POST", None)
        os.environ.pop("TIKTOK_APP_APPROVED", None)

    def test_direct_post_flag_alone_cannot_bypass_app_approval(self):
        os.environ["TIKTOK_DIRECT_POST"] = "1"
        os.environ.pop("TIKTOK_APP_APPROVED", None)
        try:
            self.assertFalse(ttk.direct_post_requested())
            job, saved, raised = self.run_with_rc(0, "publish_id: v_draft_safe\n")
        finally:
            os.environ.pop("TIKTOK_DIRECT_POST", None)
        self.assertEqual(job.get("tiktok_draft_id"), "v_draft_safe")
        self.assertNotIn("tiktok_id", job)
        self.assertIsNone(raised)

    def test_an_inbox_draft_is_not_a_publish(self):
        # المسار الافتراضي: مسودة في الإنبوكس. publish_id موجود، بس مش نشر.
        job, saved, raised = self.run_with_rc(0, "publish_id: v_draft_9\n")
        self.assertEqual(job.get("tiktok_draft_id"), "v_draft_9")
        self.assertTrue(job.get("tiktok_done"), "draft handoff is complete, not a public post")
        self.assertNotIn("tiktok_id", job)
        self.assertNotIn("tiktok_upload_uncertain", job)
        self.assertIsNone(raised)

    def test_exit_zero_without_a_publish_id_is_uncertain(self):
        job, saved, raised = self.run_with_rc(0, "done\n")
        self.assertFalse(job.get("tiktok_done", False))
        self.assertNotIn("tiktok_id", job)
        self.assertTrue(job.get("tiktok_upload_uncertain"))
        self.assertTrue(raised, "no publish_id means nothing proves the upload")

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
        self.run_with_rc(0, "publish_id: v_pub_123\n")
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "tiktok_desc.txt")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
