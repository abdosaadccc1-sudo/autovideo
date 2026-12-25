"""نشر فيديو موجود: كل حالة تترفض قبل الرفع، والرفع نفسه بـmock.

الملف ده بيحمي القناة من نشر مكرر: أي علامة إن الفيديو اترفع أو ممكن يكون
اترفع، أو إن الحالة مش فيها job، لازم توقف قبل أي نداء شبكة.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from autovideo.publish import existing


def _job(**kw):
    j = {"title": "عنوان تجربة", "scenes": [{}]}
    j.update(kw)
    return j


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.video = os.path.join(self.dir, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * existing.MIN_BYTES)

    def test_a_real_video_and_a_job_pass(self):
        self.assertEqual(existing.check(_job(review_clear=True), self.video),
                         existing.MIN_BYTES)

    def test_no_job_is_refused(self):
        with self.assertRaises(existing.Refused):
            existing.check({}, self.video)

    def test_missing_file_is_refused(self):
        with self.assertRaises(existing.Refused):
            existing.check(_job(), os.path.join(self.dir, "nope.mp4"))

    def test_a_tiny_file_is_refused(self):
        small = os.path.join(self.dir, "small.mp4")
        with open(small, "wb") as f:
            f.write(b"x" * 10)
        with self.assertRaises(existing.Refused):
            existing.check(_job(), small)

    def test_an_already_uploaded_job_is_refused(self):
        with self.assertRaises(existing.Refused):
            existing.check(_job(video_id="abc123"), self.video)

    def test_an_uncertain_upload_is_refused(self):
        with self.assertRaises(existing.Refused):
            existing.check(_job(yt_upload_uncertain=True), self.video)

    def test_no_review_clearance_on_the_artifact_is_refused(self):
        with self.assertRaises(existing.Refused) as ctx:
            existing.check(_job(), self.video)
        self.assertIn("review_clear", str(ctx.exception))

    def test_a_flagged_claim_left_in_the_narration_is_refused(self):
        job = _job(review_clear=True, review_flagged_unchanged=9,
                   review_top_flag="صفية بنت حيي")
        with self.assertRaises(existing.Refused) as ctx:
            existing.check(job, self.video)
        msg = str(ctx.exception)
        self.assertIn("9", msg)
        self.assertIn("صفية بنت حيي", msg)

    def test_a_cleared_job_passes(self):
        self.assertEqual(existing.check(_job(review_clear=True), self.video),
                         existing.MIN_BYTES)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.video = os.path.join(self.dir, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * existing.MIN_BYTES)
        self.state = os.path.join(self.dir, "state.json")
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"job": _job(review_clear=True), "used_topics": []}, f,
                  ensure_ascii=False)
        self.logs = []

    def _log(self, *a, **k):
        self.logs.append(" ".join(str(x) for x in a))

    def test_it_uploads_with_the_given_privacy_and_records_the_id(self):
        saved = {}
        with mock.patch.object(existing.youtube_platform, "upload_youtube",
                               return_value="vid42") as up:
            vid = existing.publish(self.state, self.video, cfg={},
                                   privacy="unlisted", save=saved.update,
                                   log=self._log)
        self.assertEqual(vid, "vid42")
        self.assertEqual(up.call_args.kwargs["privacy"], "unlisted")
        self.assertEqual(saved["job"]["video_id"], "vid42")
        self.assertTrue(saved["job"]["uploaded"])
        self.assertTrue(any("https://youtu.be/vid42" in l for l in self.logs))

    def test_no_id_means_nothing_is_recorded(self):
        saved = {}
        with mock.patch.object(existing.youtube_platform, "upload_youtube",
                               return_value=None):
            vid = existing.publish(self.state, self.video, cfg={},
                                   save=saved.update, log=self._log)
        self.assertIsNone(vid)
        self.assertEqual(saved, {})

    def test_a_refused_state_never_reaches_the_network(self):
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"job": _job(video_id="old")}, f, ensure_ascii=False)
        with mock.patch.object(existing.youtube_platform, "upload_youtube") as up:
            with self.assertRaises(existing.Refused):
                existing.publish(self.state, self.video, cfg={}, log=self._log)
        self.assertFalse(up.called)

    def test_main_returns_1_for_a_missing_file(self):
        rc = existing.main([self.state, os.path.join(self.dir, "nope.mp4")])
        self.assertEqual(rc, 1)

    def test_main_returns_2_without_two_arguments(self):
        self.assertEqual(existing.main([self.state]), 2)

    def test_save_to_writes_the_same_file_in_utf8(self):
        save = existing.save_to(self.state)
        st = {"job": _job(title="عنوان عربي")}
        save(st)
        with open(self.state, encoding="utf-8") as f:
            back = json.load(f)
        self.assertEqual(back["job"]["title"], "عنوان عربي")


if __name__ == "__main__":
    unittest.main()
