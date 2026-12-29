#!/usr/bin/env python3
"""قاعدة النشر: منصة مطلوبة ماتتحسبش منشورة غير بمعرّف منصة حقيقي.

تيك توك كان بياخد `tiktok_done` مكان المعرّف، والمسودة اللي بتترفع للإنبوكس
بتخليه True - يعني تشغيل أخضر و"اتنشر" من غير أي فيديو منشور.
"""
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import prep, state
from autovideo.pipeline import build


class PlatformCompleteTests(unittest.TestCase):
    def test_a_tiktok_draft_is_an_accepted_handoff_but_not_a_public_post(self):
        job = {"tiktok_draft_id": "v_draft_1", "tiktok_done": True}
        self.assertTrue(state.platform_complete(job, {"tt": True}))
        self.assertFalse(bool(job.get("tiktok_id")))

    def test_a_real_tiktok_publish_id_counts_as_published(self):
        self.assertTrue(state.platform_complete({"tiktok_id": "v_pub_1"}, {"tt": True}))

    def test_an_optional_tiktok_still_never_blocks_the_job(self):
        self.assertTrue(state.platform_complete({}, {"tt": False}))


class PublishGapsTests(unittest.TestCase):
    def test_a_draft_is_not_reported_as_a_failed_delivery(self):
        job = {"required_uploads": {"tt": True}, "tiktok_done": True,
               "tiktok_draft_id": "v_draft_1"}
        self.assertEqual(build.publish_gaps(job), [])

    def test_a_real_id_closes_the_gap(self):
        job = {"required_uploads": {"tt": True}, "tiktok_id": "v_pub_1"}
        self.assertEqual(build.publish_gaps(job), [])


class MarkPublishedTests(unittest.TestCase):
    def test_the_record_keeps_the_real_tiktok_id(self):
        base = tempfile.mkdtemp()
        rec = {"slot": "video", "publish_at": "2026-12-28 08:30", "revision": 1,
               "status": "ready"}
        prep.mark_published(rec, {"video_id": "yt1", "tiktok_id": "v_pub_1"},
                            base=base, log=lambda *a: None)
        got = prep.latest("video", "2026-12-28 08:30", base=base)["published"]
        self.assertEqual(got["tiktok_id"], "v_pub_1")
        self.assertTrue(got["tiktok"])

    def test_a_draft_alone_is_not_recorded_as_published(self):
        base = tempfile.mkdtemp()
        rec = {"slot": "video", "publish_at": "2026-12-28 08:30", "revision": 1,
               "status": "ready"}
        prep.mark_published(rec, {"video_id": "yt1", "tiktok_done": True,
                                  "tiktok_draft_id": "v_draft_1"},
                            base=base, log=lambda *a: None)
        got = prep.latest("video", "2026-12-28 08:30", base=base)["published"]
        self.assertFalse(got["tiktok"])
        self.assertEqual(got["tiktok_id"], "")
        self.assertEqual(got["tiktok_draft_id"], "v_draft_1")
        self.assertEqual(got["tiktok_status"], "draft_pending_app_approval")


if __name__ == "__main__":
    unittest.main(verbosity=2)
