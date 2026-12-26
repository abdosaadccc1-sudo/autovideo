#!/usr/bin/env python3
"""قاعدة البناء قبل النشر بـ١٠ ساعات والموافقة قبل النشر."""
import datetime
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import review_gate as gate

PUBLISH = datetime.datetime(2026, 12, 27, 8, 17, 0)


class LeadTimeTests(unittest.TestCase):
    def test_the_build_is_ten_hours_before_the_publish_slot(self):
        self.assertEqual(gate.build_at(PUBLISH), datetime.datetime(2026, 12, 26, 22, 17, 0))

    def test_staging_records_the_slot_the_build_time_and_the_review_state(self):
        job = {}
        gate.stage(job, PUBLISH, now=datetime.datetime(2026, 12, 26, 22, 20))
        self.assertEqual(job["publish_after"], "2026-12-27T08:17:00")
        self.assertEqual(job["build_at"], "2026-12-26T22:17:00")
        self.assertEqual(job["review"]["status"], gate.STATUS_WAITING)


class PublishGateTests(unittest.TestCase):
    def staged(self):
        job = {"kind": "video", "title": "عنوان", "final": "/w/final.mp4"}
        gate.stage(job, PUBLISH, now=datetime.datetime(2026, 12, 26, 22, 20))
        return job

    def test_it_does_not_publish_without_a_recorded_approval(self):
        ok, why = gate.can_publish(self.staged(), now=PUBLISH)
        self.assertFalse(ok)
        self.assertIn("موافقة", why)

    def test_it_does_not_publish_before_the_slot_even_when_approved(self):
        job = self.staged()
        gate.approve(job, now=datetime.datetime(2026, 12, 26, 23, 0))
        ok, why = gate.can_publish(job, now=datetime.datetime(2026, 12, 27, 6, 0))
        self.assertFalse(ok)
        self.assertIn("قبل الموعد", why)

    def test_it_publishes_at_the_slot_after_approval(self):
        job = self.staged()
        gate.approve(job, now=datetime.datetime(2026, 12, 26, 23, 0))
        ok, why = gate.can_publish(job, now=PUBLISH)
        self.assertTrue(ok, why)

    def test_a_rejection_blocks_publishing_for_good(self):
        job = self.staged()
        gate.reject(job, why="الصوت واطي")
        ok, why = gate.can_publish(job, now=PUBLISH)
        self.assertFalse(ok)
        self.assertIn("رفض", why)

    def test_a_job_that_was_never_staged_cannot_publish(self):
        ok, why = gate.can_publish({}, now=PUBLISH)
        self.assertFalse(ok)
        self.assertIn("موعد", why)

    def test_the_review_copy_carries_the_video_and_the_carousel(self):
        job = {"kind": "video", "title": "عنوان", "final": "/w/final.mp4",
               "carousel": {"slides": ["/w/c/slide_01.jpg"], "manifest": "/w/c/manifest.json"}}
        gate.stage(job, PUBLISH, now=datetime.datetime(2026, 12, 26, 22, 20))
        copy = gate.review_copy(job)
        self.assertIn("/w/final.mp4", copy["files"])
        self.assertIn("/w/c/slide_01.jpg", copy["files"])
        self.assertEqual(copy["publish_after"], "2026-12-27T08:17:00")

    def test_nothing_to_send_when_no_file_is_ready(self):
        job = {}
        gate.stage(job, PUBLISH, now=datetime.datetime(2026, 12, 26, 22, 20))
        self.assertIsNone(gate.review_copy(job))


if __name__ == "__main__":
    unittest.main(verbosity=2)
