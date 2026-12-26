#!/usr/bin/env python3
"""adhkar/publish.py: النشر على يوتيوب وفيسبوك من غير state."""
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.adhkar import publish


class PublishTests(unittest.TestCase):
    def test_fixed_desc_returns_text_verbatim(self):
        fn = publish.fixed_desc("وصف\n\n#وسم")
        self.assertEqual(fn({"title": "x"}, "youtube"), "وصف\n\n#وسم")

    def test_job_shape(self):
        j = publish._job("عنوان طويل " * 20, "وصف")
        self.assertLessEqual(len(j["title"]), 100)
        self.assertEqual(j["tags"], publish.TAGS)
        self.assertEqual(j["sources"], [])

    def test_youtube_passes_public_and_no_state(self):
        seen = {}
        def fake(job, path, st=None, save_callback=None, build_desc_fn=None,
                 privacy=None, cfg=None):
            seen.update(dict(st=st, privacy=privacy, desc=build_desc_fn(job, "youtube")))
            return "yt-9"
        with mock.patch.object(publish.youtube, "upload_youtube", fake):
            vid = publish.publish_youtube("/v.mp4", "عنوان", "وصف", log=lambda m: None)
        self.assertEqual(vid, "yt-9")
        self.assertIsNone(seen["st"])
        self.assertEqual(seen["privacy"], "public")
        self.assertEqual(seen["desc"], "وصف")

    def test_youtube_failure_returns_none_and_logs(self):
        msgs = []
        with mock.patch.object(publish.youtube, "upload_youtube",
                               side_effect=RuntimeError("boom")):
            self.assertIsNone(publish.publish_youtube("/v.mp4", "t", "d", log=msgs.append))
        self.assertIn("boom", msgs[0])

    def test_youtube_missing_id_is_an_error(self):
        msgs = []
        with mock.patch.object(publish.youtube, "upload_youtube", lambda *a, **k: None):
            self.assertIsNone(publish.publish_youtube("/v.mp4", "t", "d", log=msgs.append))
        self.assertIn("id", msgs[0])

    def test_facebook_no_thumbnail(self):
        seen = {}
        def fake(job, path, st=None, save_callback=None, build_desc_fn=None,
                 attach_thumb=True, thumb_fn=None, cfg=None, route="video"):
            seen["attach_thumb"] = attach_thumb
            return "fb-1"
        with mock.patch.object(publish.facebook, "upload_facebook", fake):
            self.assertEqual(publish.publish_facebook("/v.mp4", "t", "d", log=lambda m: None), "fb-1")
        self.assertFalse(seen["attach_thumb"])

    def test_every_route_is_open_on_facebook_now(self):
        # قرار المالك ٢٦ ديسمبر ٢٠٢٦: كل المسارات ترفع على فيسبوك، فالأذكار
        # والقرآن مابقوش مقفولين بالإعداد.
        for route in ("video", "quotes", "adhkar", "quran"):
            self.assertTrue(publish.facebook.enabled_for(route), route)

    def test_a_route_outside_the_list_is_still_skipped(self):
        # مسار مش في القايمة لسه بيتخطى بسبب واحد واضح، مش بيحاول.
        orig = publish.facebook.FACEBOOK_ENABLED_ROUTES
        publish.facebook.FACEBOOK_ENABLED_ROUTES = ("video",)
        msgs = []
        try:
            self.assertFalse(publish.upload_facebook_story(
                "/v.mp4", {"fb_page_id": "1", "fb_page_token": "t"}, log=msgs.append))
        finally:
            publish.facebook.FACEBOOK_ENABLED_ROUTES = orig
        self.assertIn("SKIPPED by configuration", msgs[0])

    def test_story_without_credentials_is_skipped(self):
        msgs = []
        orig = publish.facebook.FACEBOOK_ENABLED_ROUTES
        publish.facebook.FACEBOOK_ENABLED_ROUTES = ("video", "adhkar")
        try:
            self.assertFalse(publish.upload_facebook_story("/v.mp4", {}, log=msgs.append))
        finally:
            publish.facebook.FACEBOOK_ENABLED_ROUTES = orig
        self.assertIn("fb_page_id", msgs[0])

    def test_story_three_phases(self):
        calls = []

        class R:
            def __init__(self, code, payload=None):
                self.status_code = code
                self._p = payload or {}
                self.text = "err"
            def json(self):
                return self._p

        class H:
            def post(self, url, **kw):
                calls.append((url, kw))
                if "upload_phase" not in kw.get("data", {}):
                    return R(200)
                if kw["data"]["upload_phase"] == "start":
                    return R(200, {"video_id": "v1", "upload_url": "https://up"})
                return R(200)

        orig = publish.facebook.FACEBOOK_ENABLED_ROUTES
        publish.facebook.FACEBOOK_ENABLED_ROUTES = ("video", "adhkar")
        try:
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "v.mp4")
                open(p, "wb").write(b"x")
                ok = publish.upload_facebook_story(
                    p, {"fb_page_id": "1", "fb_page_token": "tok"}, http=H(),
                    log=lambda m: None)
        finally:
            publish.facebook.FACEBOOK_ENABLED_ROUTES = orig
        self.assertTrue(ok)
        self.assertEqual(len(calls), 3)
        self.assertIn(publish.FB_STORY_VERSION, calls[0][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
