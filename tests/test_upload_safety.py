#!/usr/bin/env python3
"""أمان الرفع على يوتيوب وفيسبوك: المعرّف، وعلامة "مش عارفين"، وتسجيل الفشل.

كل النداءات وهمية: مفيش نت، ولا config.json، ولا كتابة في upload_errors.jsonl
بتاع المشروع.
"""
import os
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import FakeRequests, FakeResponse

from autovideo import upload_log
from autovideo.errors import QuotaStop
from autovideo.publish import facebook as fb
from autovideo.publish import youtube as yt


class UploadSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name)
        self.http = FakeRequests()
        self.saved = []
        self.notified = []
        self._orig = (yt.requests, fb.requests, yt.notify_upload_failure,
                      fb.notify_upload_failure, upload_log.UPLOAD_LOG)
        yt.requests = self.http
        fb.requests = self.http
        yt.notify_upload_failure = lambda *a, **k: self.notified.append(a)
        fb.notify_upload_failure = lambda *a, **k: self.notified.append(a)
        upload_log.UPLOAD_LOG = os.path.join(self.tmp.name, "upload_errors.jsonl")
        # مسار النشر مقفول على فيسبوك (مفيش إعداد خصوصية)، لكن الميكانيكا هنا
        # لسه بتتختبر: المعرّف، علامة «مش عارفين»، وتسجيل الفشل.
        self._blocked_orig = fb._blocked
        fb._blocked = lambda log=print: False
        # نقطة الاستخراج الواحدة بتسأل /{page_id}?fields=access_token قبل أي
        # نداء على الجراف، فالفيك بيرجّع توكن صفحة جاهز. والكاش بيتفضّى عشان
        # كل اختبار يبدأ من غير توكن محفوظ من اللي قبله.
        fb.reset_page_token_cache()
        self.http.get_fn = lambda url, **k: FakeResponse(
            200, {"access_token": "page-token", "id": "mock-page"})

    def tearDown(self):
        fb._blocked = self._blocked_orig
        fb.reset_page_token_cache()
        (yt.requests, fb.requests, yt.notify_upload_failure,
         fb.notify_upload_failure, upload_log.UPLOAD_LOG) = self._orig
        self.tmp.cleanup()

    def _save(self, st):
        self.saved.append(repr(st))

    def _errors(self):
        p = Path(self.tmp.name) / "upload_errors.jsonl"
        if not p.exists():
            return []
        return [x for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    # ---------- يوتيوب ----------

    def yt_upload(self, job, state=None):
        return yt.upload_youtube(job, self.video, state or {}, self._save,
                                 cfg={"privacy": "private"},
                                 build_desc_fn=lambda j, p=None: "d",
                                 headers_fn=lambda: {"Authorization": "Bearer fake"},
                                 find_fn=lambda h, t: None)

    def test_youtube_success_saves_id_and_clears_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})
        self.http.put_fn = lambda url, **k: FakeResponse(200, {"id": "yt-123"})
        job = {"title": "Mock title"}
        self.assertEqual(self.yt_upload(job), "yt-123")
        self.assertEqual(job["video_id"], "yt-123")
        self.assertNotIn("yt_upload_uncertain", job)
        self.assertGreaterEqual(len(self.saved), 2)

    def test_youtube_server_error_keeps_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})
        self.http.put_fn = lambda url, **k: FakeResponse(503, text="temporary")
        job = {"title": "Mock title"}
        with self.assertRaises(helpers.requests.HTTPError):
            self.yt_upload(job)
        self.assertTrue(job.get("yt_upload_uncertain"))

    def test_youtube_network_error_keeps_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})

        def boom(url, **k):
            raise helpers.requests.ConnectionError("offline")

        self.http.put_fn = boom
        job = {"title": "Mock title"}
        with self.assertRaises(helpers.requests.ConnectionError):
            self.yt_upload(job)
        self.assertTrue(job.get("yt_upload_uncertain"))

    def test_youtube_quota_rejection_clears_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})
        self.http.put_fn = lambda url, **k: FakeResponse(429, {})
        job = {"title": "Mock title"}
        with self.assertRaises(QuotaStop):
            self.yt_upload(job)
        self.assertNotIn("yt_upload_uncertain", job)

    def test_youtube_missing_id_keeps_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})
        self.http.put_fn = lambda url, **k: FakeResponse(200, {})
        job = {"title": "Mock title"}
        self.assertIsNone(self.yt_upload(job))
        self.assertTrue(job.get("yt_upload_uncertain"))

    def test_youtube_http_failure_is_written_to_upload_errors(self):
        self.http.post_fn = lambda url, **k: FakeResponse(
            200, {}, {"Location": "https://upload.invalid/session"})
        self.http.put_fn = lambda url, **k: FakeResponse(503, text="temporary")
        with self.assertRaises(helpers.requests.HTTPError):
            self.yt_upload({"title": "Mock title"})
        self.assertTrue(self._errors(), "failed upload must leave a line in upload_errors.jsonl")

    # ---------- فيسبوك ----------

    def fb_upload(self, job, state=None, **kw):
        return fb.upload_facebook(job, self.video, state or {}, self._save,
                                  cfg={"fb_page_id": "mock-page", "fb_page_token": "mock-token"},
                                  build_desc_fn=lambda j, p=None: "d", **kw)

    def test_facebook_success_saves_id_and_clears_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(200, {"id": "fb-123"})
        job = {"title": "Mock title"}
        self.assertEqual(self.fb_upload(job), "fb-123")
        self.assertEqual(job["fb_video_id"], "fb-123")
        self.assertNotIn("fb_upload_uncertain", job)

    def test_facebook_missing_id_keeps_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(200, {})
        job = {"title": "Mock title"}
        self.assertIsNone(self.fb_upload(job))
        self.assertTrue(job.get("fb_upload_uncertain"))

    def test_facebook_network_error_keeps_uncertain(self):
        def boom(url, **k):
            raise helpers.requests.ConnectionError("offline")

        self.http.post_fn = boom
        job = {"title": "Mock title"}
        self.assertIsNone(self.fb_upload(job))
        self.assertTrue(job.get("fb_upload_uncertain"))

    def test_facebook_server_error_keeps_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(503, text="temporary")
        job = {"title": "Mock title"}
        self.assertIsNone(self.fb_upload(job))
        self.assertTrue(job.get("fb_upload_uncertain"))

    def test_facebook_definite_rejection_clears_uncertain(self):
        self.http.post_fn = lambda url, **k: FakeResponse(400, text="bad request")
        job = {"title": "Mock title"}
        self.assertIsNone(self.fb_upload(job))
        self.assertNotIn("fb_upload_uncertain", job)

    def test_facebook_rejection_is_written_to_upload_errors(self):
        self.http.post_fn = lambda url, **k: FakeResponse(400, text="bad request")
        self.fb_upload({"title": "Mock title"})
        self.assertTrue(self._errors())

    def test_facebook_without_page_keys_skips(self):
        job = {"title": "Mock title"}
        self.assertIsNone(fb.upload_facebook(job, self.video, {}, self._save, cfg={},
                                             build_desc_fn=lambda j, p=None: "d"))
        self.assertEqual(self.http.calls, [])

    def test_facebook_thumbnail_rejected_retries_without_it(self):
        calls = []

        def post(url, **k):
            calls.append(k.get("files") or {})
            if "thumb" in (k.get("files") or {}):
                return FakeResponse(400, text="bad thumb")
            return FakeResponse(200, {"id": "fb-1"})

        self.http.post_fn = post
        thumb = Path(self.tmp.name) / "thumb.jpg"
        thumb.write_bytes(b"j" * 2000)
        job = {"title": "Mock title"}
        self.assertEqual(self.fb_upload(job, thumb_fn=lambda j: str(thumb)), "fb-1")
        self.assertEqual(len(calls), 2)
        self.assertIn("thumb", calls[0])
        self.assertNotIn("thumb", calls[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
