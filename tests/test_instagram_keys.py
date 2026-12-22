#!/usr/bin/env python3
"""مفاتيح إنستجرام: config.json فيه fb_page_token مش page_token."""
import os
import tempfile
import time
import unittest
from pathlib import Path

import helpers
from helpers import FakeResponse

from autovideo.publish import instagram as ig


class FakeHTTP:
    def __init__(self):
        self.calls = []

    def post(self, url, *a, **k):
        data = k.get("data")
        self.calls.append({"url": url,
                           "data": data if isinstance(data, dict) else {},
                           "headers": k.get("headers") or {}})
        if "media_publish" in url:
            return FakeResponse(200, {"id": "media-1"})
        if url.endswith("/media"):
            return FakeResponse(200, {"id": "c1", "uri": "https://upload.invalid/u"})
        return FakeResponse(200, {})

    def get(self, url, *a, **k):
        params = k.get("params")
        self.calls.append({"url": url, "data": params if isinstance(params, dict) else {},
                           "headers": {}})
        return FakeResponse(200, {"status_code": "FINISHED"})


class StoryTokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name, "v.mp4")
        self._orig_trim = ig._trim
        self._orig_sleep = time.sleep
        ig._trim = lambda path, max_sec=ig.IG_TRIM_SECONDS: (path, False)
        time.sleep = lambda s: None
        self.http = FakeHTTP()

    def tearDown(self):
        ig._trim = self._orig_trim
        time.sleep = self._orig_sleep
        self.tmp.cleanup()

    def _tokens_used(self):
        return {c["data"].get("access_token") for c in self.http.calls
                if c["data"].get("access_token")}

    def test_uses_fb_page_token(self):
        cfg = {"ig_user_id": "1789", "fb_page_token": "NEWTOK"}
        result = ig.publish_instagram_story({}, self.video, cfg, http=self.http)
        self.assertEqual(result, "media-1")
        self.assertEqual(self._tokens_used(), {"NEWTOK"})
        self.assertIn("1789", self.http.calls[0]["url"])

    def test_still_accepts_old_name(self):
        cfg = {"ig_user_id": "1789", "page_token": "OLDTOK"}
        self.assertEqual(ig.publish_instagram_story({}, self.video, cfg, http=self.http),
                         "media-1")
        self.assertEqual(self._tokens_used(), {"OLDTOK"})

    def test_fb_page_token_wins_when_both_exist(self):
        cfg = {"ig_user_id": "1789", "fb_page_token": "NEW", "page_token": "OLD"}
        ig.publish_instagram_story({}, self.video, cfg, http=self.http)
        self.assertEqual(self._tokens_used(), {"NEW"})

    def test_no_token_sends_nothing(self):
        cfg = {"ig_user_id": "1789"}
        self.assertIsNone(ig.publish_instagram_story({}, self.video, cfg, http=self.http))
        self.assertEqual(self.http.calls, [])


class SingleSourceOfKeysTests(unittest.TestCase):
    """كل قراءة للتوكن بتمر من config، عشان مفيش ملف يقرأ الاسم القديم لوحده."""

    def test_instagram_module_does_not_read_tokens_directly(self):
        src = Path(ig.__file__).read_text(encoding="utf-8")
        self.assertNotIn('cfg.get("page_token")', src)
        self.assertNotIn('cfg.get("fb_page_token")', src)
        self.assertIn("config.page_token(", src)
        self.assertIn("config.ig_user_id(", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
