#!/usr/bin/env python3
"""set_thumbnail: إعادة محاولة واحدة + تنبيه، من غير ما النشر يتوقف.

اللي بيتحرس هنا: خطأ مؤقت (5xx/شبكة) بيتعاد مرة واحدة، وخطأ نهائي (403)
مايتعادش، والفشل النهائي بيطلع تنبيه بدل سطر في اللوج وخلاص.
"""
import unittest
from unittest import mock

import helpers
from helpers import FakeRequests, FakeResponse

from autovideo.publish import youtube


class ThumbRetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = helpers.tempdir()
        self.http = FakeRequests()
        self.img = helpers.temp_video(self.tmp.name, "thumb.jpg")
        self._sleep = mock.patch("autovideo.publish.youtube.time.sleep")
        self.sleep = self._sleep.start()
        self._notify = mock.patch("autovideo.publish.youtube.notify_upload_failure")
        self.notify = self._notify.start()

    def tearDown(self):
        self._notify.stop()
        self._sleep.stop()
        self.tmp.cleanup()

    def _run(self, job=None):
        return youtube.set_thumbnail(job or {"title": "t"}, "vid", lambda j: self.img,
                                     headers_fn=lambda: {"Authorization": "Bearer x"},
                                     http=self.http)

    def test_transient_error_retries_then_succeeds(self):
        codes = [FakeResponse(503, {}, text="busy"), FakeResponse(200, {})]
        self.http.post_fn = lambda url, **k: codes.pop(0)
        self.assertTrue(self._run())
        self.assertEqual(len(self.http.calls), 2)
        self.sleep.assert_called_once()
        self.notify.assert_not_called()

    def test_final_error_is_not_retried(self):
        self.http.post_fn = lambda url, **k: FakeResponse(403, {}, text="no scope")
        self.assertFalse(self._run())
        self.assertEqual(len(self.http.calls), 1)
        self.notify.assert_called_once()

    def test_two_failures_notify_once(self):
        self.http.post_fn = lambda url, **k: FakeResponse(500, {}, text="boom")
        self.assertFalse(self._run())
        self.assertEqual(len(self.http.calls), 2)
        self.notify.assert_called_once()

    def test_network_error_is_retried(self):
        calls = {"n": 0}

        def flaky(url, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("connection reset")
            return FakeResponse(200, {})
        self.http.post_fn = flaky
        self.assertTrue(self._run())
        self.assertEqual(len(self.http.calls), 2)

    def test_alert_carries_the_video_id(self):
        # التنبيه لازم يقول أنهي فيديو، وإلا محدش يعرف يصلح إيه
        self.http.post_fn = lambda url, **k: FakeResponse(403, {}, text="no scope")
        self.assertFalse(self._run())
        reason = self.notify.call_args[0][2]
        self.assertIn("vid", reason)
        self.assertIn("403", reason)

    def test_generation_failure_notifies_and_posts_nothing(self):
        def boom(job):
            raise RuntimeError("draw failed")
        self.assertFalse(youtube.set_thumbnail({"title": "t"}, "vid", boom,
                                               headers_fn=lambda: {}, http=self.http))
        self.assertEqual(self.http.calls, [])
        self.notify.assert_called_once()

    def test_missing_image_notifies(self):
        self.assertFalse(youtube.set_thumbnail({"title": "t"}, "vid", lambda j: None,
                                               headers_fn=lambda: {}, http=self.http))
        self.assertEqual(self.http.calls, [])
        self.notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
