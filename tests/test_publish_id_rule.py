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
    def test_a_tiktok_draft_does_not_count_as_published(self):
        self.assertFalse(state.platform_complete({"tiktok_done": True}, {"tt": True}))

    def test_a_real_tiktok_publish_id_counts_as_published(self):
        self.assertTrue(state.platform_complete({"tiktok_id": "v_pub_1"}, {"tt": True}))

    def test_an_optional_tiktok_still_never_blocks_the_job(self):
        self.assertTrue(state.platform_complete({}, {"tt": False}))


class PublishGapsTests(unittest.TestCase):
    def test_a_draft_only_shows_up_as_a_missing_platform(self):
        job = {"required_uploads": {"tt": True}, "tiktok_done": True,
               "tiktok_draft_id": "v_draft_1"}
        gaps = build.publish_gaps(job)
        self.assertEqual([name for name, _why in gaps], ["TikTok"])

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
