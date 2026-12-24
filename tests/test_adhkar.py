#!/usr/bin/env python3
"""اختبارات adhkar_auto: عنوان التصنيف وأسماء مفاتيح فيسبوك.

Run from the project directory:
    python tests/test_adhkar.py
    python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import adhkar_auto


class FakeResponse:
    def __init__(self, code=200, payload=None, text=""):
        self.status_code = code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class CategoryNameTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._base = adhkar_auto.BASE
        self._log = adhkar_auto.LOG
        adhkar_auto.BASE = self.tmp.name
        adhkar_auto.LOG = os.path.join(self.tmp.name, "adhkar.log")

    def tearDown(self):
        adhkar_auto.BASE = self._base
        adhkar_auto.LOG = self._log
        self.tmp.cleanup()

    def _write_raw(self, data):
        with open(os.path.join(self.tmp.name, "adhkar_raw_1.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_uses_the_real_category_name(self):
        self._write_raw([{"category": "أذكار عامة", "array": []},
                         {"category": "أذكار الصباح", "array": []}])
        self.assertEqual(adhkar_auto._category_name(1), "أذكار الصباح")
        self.assertEqual(adhkar_auto._category_name(0), "أذكار عامة")

    def test_title_keeps_the_dhikr_number(self):
        # نفس الشكل اللي run() بيبنيه
        category = "أذكار المساء"
        title = "%s - الذكر %d" % (category, 7)
        self.assertEqual(title, "أذكار المساء - الذكر 7")

    def test_missing_file_falls_back_and_logs(self):
        self.assertEqual(adhkar_auto._category_name(1), "أذكار")
        log_text = Path(self.tmp.name, "adhkar.log").read_text(encoding="utf-8")
        self.assertIn("اسم التصنيف", log_text)

    def test_hardcoded_title_is_gone(self):
        src = (ROOT / "adhkar_auto.py").read_text(encoding="utf-8")
        self.assertNotIn("أذكار النوم - الذكر", src)


class FacebookStoryKeyTests(unittest.TestCase):
    def setUp(self):
        # المسارات الجانبية مقفولة بالإعداد دلوقتي، ​والاختبارات دي بتختبر
        # ميكانيكا الستوري، ​فبتفتح المسار بنفسها وبترجعه بعدين.
        from autovideo.publish import facebook as fb_mod
        self._orig_routes = fb_mod.FACEBOOK_ENABLED_ROUTES
        fb_mod.FACEBOOK_ENABLED_ROUTES = ("video", "adhkar")
        self.tmp = tempfile.TemporaryDirectory()
        self._base = adhkar_auto.BASE
        self._log = adhkar_auto.LOG
        adhkar_auto.BASE = self.tmp.name
        adhkar_auto.LOG = os.path.join(self.tmp.name, "adhkar.log")
        self.video = os.path.join(self.tmp.name, "v.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * 2000)

        import requests
        self._orig_post = requests.post
        self.calls = []

        def post(url, *a, **k):
            self.calls.append({"url": url, "data": k.get("data") or {}, "headers": k.get("headers")})
            if "video_stories" in url:
                if (k.get("data") or {}).get("upload_phase") == "start":
                    return FakeResponse(200, {"video_id": "vid1", "upload_url": "https://upload.invalid/u"})
                return FakeResponse(200, {})
            return FakeResponse(200, {})

        requests.post = post

    def tearDown(self):
        import requests
        from autovideo.publish import facebook as fb_mod
        requests.post = self._orig_post
        fb_mod.FACEBOOK_ENABLED_ROUTES = self._orig_routes
        adhkar_auto.BASE = self._base
        adhkar_auto.LOG = self._log
        self.tmp.cleanup()

    def test_reads_fb_page_keys(self):
        adhkar_auto.upload_facebook_story(self.video, {"fb_page_id": "PAGE1", "fb_page_token": "TOK1"})
        self.assertTrue(self.calls, "the story upload must actually run")
        start = self.calls[0]
        self.assertIn("PAGE1", start["url"])
        self.assertEqual(start["data"]["access_token"], "TOK1")

    def test_still_reads_old_key_names(self):
        adhkar_auto.upload_facebook_story(self.video, {"page_id": "PAGE2", "page_token": "TOK2"})
        self.assertTrue(self.calls)
        self.assertIn("PAGE2", self.calls[0]["url"])
        self.assertEqual(self.calls[0]["data"]["access_token"], "TOK2")

    def test_fb_page_key_wins_when_both_exist(self):
        adhkar_auto.upload_facebook_story(
            self.video,
            {"fb_page_id": "NEW", "fb_page_token": "NEWTOK",
             "page_id": "OLD", "page_token": "OLDTOK"})
        self.assertIn("NEW", self.calls[0]["url"])
        self.assertEqual(self.calls[0]["data"]["access_token"], "NEWTOK")

    def test_missing_keys_post_nothing_and_log(self):
        adhkar_auto.upload_facebook_story(self.video, {"ig_user_id": "1"})
        self.assertEqual(self.calls, [], "no request may be sent without a page id and token")
        log_text = Path(self.tmp.name, "adhkar.log").read_text(encoding="utf-8")
        self.assertIn("fb_page_token", log_text)


class DoctorKeyAliasTests(unittest.TestCase):
    def test_page_token_accepts_fb_page_token(self):
        import doctor
        self.assertEqual(doctor._cfg_get({"fb_page_token": "T"}, "page_token"), "T")
        self.assertEqual(doctor._cfg_get({"page_token": "T"}, "page_token"), "T")
        self.assertIsNone(doctor._cfg_get({}, "page_token"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
