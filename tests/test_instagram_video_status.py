#!/usr/bin/env python3
"""الريل والستوري على إنستجرام: انتظار FINISHED قبل media_publish.

الثغرة اللي الاختبارات دي بتقفلها: لوبات الانتظار في `upload_instagram_reel`
و`publish_instagram_story` كانت بتنشر بعد اللوب مهما كانت النتيجة — لو الحالة
ما وصلتش FINISHED بعد 20/30 قراءة كان النشر بيحصل برضه، وده بيرجع
9007/2207027 «الوسائط غير جاهزة للنشر». وكان كمان بينام 5 ثواني قبل أول قراءة
حتى لو الحاوية جاهزة على طول.

مفيش أي نداء شبكة هنا: HTTP وهمي، و`sleep` متسجل مش بينام.
"""
import os
import tempfile
import time
import unittest

import helpers
from helpers import FakeResponse

from autovideo.publish import instagram as ig


class FakeHTTP:
    """Graph وهمي للريل/الستوري: إنشاء حاوية، رفع، حالة، نشر."""

    def __init__(self, statuses=None, publish=None):
        self.statuses = list(statuses or ["FINISHED"])
        self.publish_responses = list(publish or [FakeResponse(200, {"id": "MEDIA1"})])
        self.calls = []
        self.status_reads = 0
        self.publishes = 0

    def post(self, url, *a, **k):
        if "media_publish" in url:
            self.publishes += 1
            self.calls.append(("publish", k.get("data") or {}))
            return self.publish_responses[min(self.publishes - 1,
                                              len(self.publish_responses) - 1)]
        if "upload.invalid" in url:
            self.calls.append(("upload", url))
            return FakeResponse(200, {})
        self.calls.append(("create", url))
        return FakeResponse(200, {"id": "c1", "uri": "https://upload.invalid/u"})

    def get(self, url, *a, **k):
        self.status_reads += 1
        self.calls.append(("status", url))
        status = self.statuses[min(self.status_reads - 1, len(self.statuses) - 1)]
        if status is None:
            raise RuntimeError("network down")
        return FakeResponse(200, {"status_code": status})

    def kinds(self):
        return [c[0] for c in self.calls]


NOT_READY = {"error": {"code": 9007, "type": "OAuthException",
                       "message": "Media ID is not available",
                       "error_subcode": 2207027}}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name, "v.mp4")
        self.cfg = {"ig_user_id": "1789", "fb_page_token": "TOK", "ig_caption": "نص"}
        self._orig_trim = ig._trim
        self._orig_sleep = time.sleep
        self.sleeps = []
        ig._trim = lambda path, max_sec=ig.IG_TRIM_SECONDS: (path, False)
        time.sleep = lambda s: self.sleeps.append(s)

    def tearDown(self):
        ig._trim = self._orig_trim
        time.sleep = self._orig_sleep
        self.tmp.cleanup()


class StoryReadinessTests(_Base):
    def test_finished_on_first_read_publishes_with_zero_waiting(self):
        """الحالة العادية: جاهزة على طول = مفيش أي انتظار (كان 5 ثواني قبل كده)."""
        http = FakeHTTP(statuses=["FINISHED"])
        result = ig.publish_instagram_story({}, self.video, self.cfg, http=http)
        self.assertEqual(result, "MEDIA1")
        self.assertEqual(self.sleeps, [])
        self.assertEqual(http.status_reads, 1)
        self.assertEqual(http.publishes, 1)

    def test_waits_between_reads_until_finished(self):
        http = FakeHTTP(statuses=["IN_PROGRESS", "IN_PROGRESS", "FINISHED"])
        result = ig.publish_instagram_story({}, self.video, self.cfg, http=http)
        self.assertEqual(result, "MEDIA1")
        self.assertEqual(self.sleeps, [5.0, 5.0])
        self.assertEqual(http.status_reads, 3)
        self.assertEqual(http.kinds()[-1], "publish")

    def test_error_status_never_publishes(self):
        http = FakeHTTP(statuses=["ERROR"])
        self.assertIsNone(ig.publish_instagram_story({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 0)
        self.assertEqual(self.sleeps, [])

    def test_expired_status_never_publishes(self):
        http = FakeHTTP(statuses=["IN_PROGRESS", "EXPIRED"])
        self.assertIsNone(ig.publish_instagram_story({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 0)

    def test_timeout_never_publishes(self):
        """ما وصلتش FINISHED بعد كل المحاولات: مفيش نشر (قبل كده كان بينشر)."""
        http = FakeHTTP(statuses=["IN_PROGRESS"])
        self.assertIsNone(ig.publish_instagram_story({}, self.video, self.cfg, http=http))
        self.assertEqual(http.status_reads, 20)
        self.assertEqual(self.sleeps, [5.0] * 19)
        self.assertEqual(http.publishes, 0)

    def test_unreadable_status_is_not_treated_as_ready(self):
        http = FakeHTTP(statuses=[None])
        self.assertIsNone(ig.publish_instagram_story({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 0)

    def test_not_ready_publish_is_retried(self):
        http = FakeHTTP(statuses=["FINISHED"],
                        publish=[FakeResponse(400, NOT_READY),
                                 FakeResponse(200, {"id": "MEDIA2"})])
        result = ig.publish_instagram_story({}, self.video, self.cfg, http=http)
        self.assertEqual(result, "MEDIA2")
        self.assertEqual(http.publishes, 2)
        self.assertEqual(self.sleeps, [5.0])

    def test_definitive_publish_error_is_not_retried(self):
        body = {"error": {"code": 100, "type": "OAuthException",
                          "message": "Invalid parameter"}}
        http = FakeHTTP(statuses=["FINISHED"], publish=[FakeResponse(400, body)])
        self.assertIsNone(ig.publish_instagram_story({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 1)
        self.assertEqual(self.sleeps, [])


class ReelReadinessTests(_Base):
    def test_finished_on_first_read_publishes_with_zero_waiting(self):
        http = FakeHTTP(statuses=["FINISHED"])
        result = ig.upload_instagram_reel({}, self.video, self.cfg, http=http)
        self.assertEqual(result, "MEDIA1")
        self.assertEqual(self.sleeps, [])
        self.assertEqual(http.status_reads, 1)
        self.assertEqual(http.publishes, 1)

    def test_waits_until_finished(self):
        http = FakeHTTP(statuses=["IN_PROGRESS", "FINISHED"])
        self.assertEqual(ig.upload_instagram_reel({}, self.video, self.cfg, http=http),
                         "MEDIA1")
        self.assertEqual(self.sleeps, [5.0])

    def test_error_status_never_publishes(self):
        http = FakeHTTP(statuses=["ERROR"])
        self.assertIsNone(ig.upload_instagram_reel({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 0)

    def test_timeout_never_publishes(self):
        http = FakeHTTP(statuses=["IN_PROGRESS"])
        self.assertIsNone(ig.upload_instagram_reel({}, self.video, self.cfg, http=http))
        self.assertEqual(http.status_reads, 30)
        self.assertEqual(http.publishes, 0)

    def test_not_ready_publish_is_retried_then_gives_up(self):
        http = FakeHTTP(statuses=["FINISHED"],
                        publish=[FakeResponse(400, NOT_READY)])
        self.assertIsNone(ig.upload_instagram_reel({}, self.video, self.cfg, http=http))
        self.assertEqual(http.publishes, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
