#!/usr/bin/env python3
"""تخطي إنستجرام للفيديوهات الطويلة، وخطوة الرفع الواحدة.

الفيديو الأطول من الحد بيتخطى قبل أي طلب HTTP: سطر واحد في اللوج، مفيش
عدّاد محاولات، مفيش إشعار فشل، وإنستجرام بيتشال من متطلبات المهمة.
"""
import os
import tempfile
import unittest

import helpers
from helpers import FakeResponse

from autovideo import publish
from autovideo.errors import PermanentError
from autovideo.pipeline import build, deliver


class RecordingHTTP:
    def __init__(self, file_size=5000):
        self.calls = []
        self.file_size = file_size

    def post(self, url, *a, **k):
        self.calls.append(("post", url))
        if "media_publish" in url:
            return FakeResponse(200, {"id": "media-1"})
        if url.endswith("/media"):
            return FakeResponse(200, {"id": "c1", "uri": "https://upload.invalid/u"})
        return FakeResponse(200, {})

    def get(self, url, *a, **k):
        self.calls.append(("get", url))
        if "upload.invalid" in url:
            return FakeResponse(200, {"offset": self.file_size})
        return FakeResponse(200, {"status_code": "FINISHED"})


class DurationGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name)
        self._orig_dur = publish.instagram._duration
        self._orig_fix = publish.instagram._fix
        publish.instagram._fix = lambda p: p
        self.cfg = {"ig_user_id": "1789", "fb_page_token": "TOK"}
        self.http = RecordingHTTP()

    def tearDown(self):
        publish.instagram._duration = self._orig_dur
        publish.instagram._fix = self._orig_fix
        self.tmp.cleanup()

    def test_long_video_is_skipped_before_any_request(self):
        publish.instagram._duration = lambda p: 74.25
        job, state = {}, {}
        with self.assertRaises(publish.instagram.InstagramSkipped) as ctx:
            publish.instagram.deliver(job, self.video, state, self.cfg, http=self.http)
        self.assertEqual(self.http.calls, [], "no HTTP call may happen before the skip")
        self.assertEqual(state, {}, "a skipped upload must not persist anything")
        self.assertNotIn("ig_media_id", job)
        self.assertFalse(job.get("ig_publish_uncertain"))
        msg = str(ctx.exception)
        self.assertIn("final.mp4", msg)
        self.assertIn("74.2s", msg)
        self.assertIn(str(publish.instagram.IG_MAX_SECONDS), msg)

    def test_exactly_at_the_limit_is_allowed(self):
        publish.instagram._duration = lambda p: float(publish.instagram.IG_MAX_SECONDS)
        result = publish.instagram.deliver({}, self.video, {}, self.cfg, http=self.http)
        self.assertEqual(result, "media-1")
        self.assertTrue(self.http.calls)

    def test_short_video_still_uploads(self):
        publish.instagram._duration = lambda p: 31.0
        result = publish.instagram.deliver({}, self.video, {}, self.cfg, http=self.http)
        self.assertEqual(result, "media-1")
        self.assertEqual(len([c for c in self.http.calls if c[0] == "post"]), 2)

    def test_unmeasurable_duration_does_not_skip(self):
        publish.instagram._duration = lambda p: None
        result = publish.instagram.deliver({}, self.video, {}, self.cfg, http=self.http)
        self.assertEqual(result, "media-1")

    def test_skip_is_a_permanent_error_so_callers_do_not_retry(self):
        self.assertTrue(issubclass(publish.instagram.InstagramSkipped, PermanentError))


class DeliverStepTests(unittest.TestCase):
    """خطوة الرفع الواحدة في المسار الرئيسي، بمزودات وهمية."""

    def setUp(self):
        self.printed = []
        self.notified = []
        self.saved = []
        self.behaviour = "ok"

    def _upload(self, job, final, st, cfg, save_callback=None):
        if self.behaviour == "skip":
            raise publish.instagram.InstagramSkipped(
                "Instagram skipped: final.mp4 is 74.2s, over the 60s limit")
        if self.behaviour == "fail":
            raise RuntimeError("Meta said no")
        job["ig_media_id"] = "media-1"
        return "media-1"

    def _run(self, behaviour):
        self.behaviour = behaviour
        job = {"title": "t"}
        required = {"yt": True, "ig": True}
        job["required_uploads"] = required
        result = deliver.ig_deliver(
            job, required, "final.mp4", {"job": job},
            cfg={"ig_max_attempts": 3},
            save=lambda st: self.saved.append(st),
            notify_fn=lambda *a, **k: self.notified.append(a),
            upload_fn=self._upload,
            caption_fn=lambda job: "cap")
        return job, required, result

    def test_skip_does_not_count_as_an_attempt(self):
        import builtins
        orig = builtins.print
        builtins.print = lambda *a, **k: self.printed.append(" ".join(str(x) for x in a))
        try:
            job, required, result = self._run("skip")
        finally:
            builtins.print = orig
        self.assertEqual(result, "skipped")
        self.assertNotIn("ig_attempts", job, "a skip must not increment the attempt counter")
        self.assertEqual(self.notified, [], "a skip must not send a failure notification")
        self.assertNotIn("ig_last_error", job)
        self.assertFalse(required["ig"], "a skip drops Instagram for this job so the job can finish")
        self.assertEqual(job["ig_skipped"], "duration")
        self.assertEqual(len(self.printed), 1, "exactly one log line")
        self.assertIn("74.2s", self.printed[0])
        self.assertEqual(len(self.saved), 1, "state is still saved")

    def test_real_failure_still_counts_and_notifies(self):
        job, required, result = self._run("fail")
        self.assertEqual(result, "failed")
        self.assertEqual(job["ig_attempts"], 1)
        self.assertEqual(len(self.notified), 1)
        self.assertIn("ig_last_error", job)
        self.assertTrue(required["ig"], "one failure keeps Instagram required")

    def test_three_failures_keep_instagram_required_and_visible(self):
        """منصة فشلت مش منصة مش مطلوبة: الفشل يفضل في required ويطلع في
        publish_gaps، بدل ما يختفي ويخلي التشغيل أخضر وهو ناقص."""
        job = {"title": "t"}
        required = {"ig": True}
        job["required_uploads"] = required
        self.behaviour = "fail"
        for _ in range(3):
            deliver.ig_deliver(job, required, "final.mp4", {"job": job},
                               cfg={"ig_max_attempts": 3}, save=lambda st: None,
                               notify_fn=lambda *a, **k: None, upload_fn=self._upload,
                               caption_fn=lambda job: "cap")
        self.assertEqual(job["ig_attempts"], 3)
        self.assertTrue(required["ig"], "a real failure keeps Instagram required")
        gaps = build.publish_gaps(job)
        self.assertEqual([name for name, _why in gaps], ["Instagram"])
        self.assertIn("Meta said no", gaps[0][1])

    def test_success_changes_nothing(self):
        job, required, result = self._run("ok")
        self.assertEqual(result, "ok")
        self.assertNotIn("ig_attempts", job)
        self.assertEqual(self.notified, [])
        self.assertTrue(required["ig"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
