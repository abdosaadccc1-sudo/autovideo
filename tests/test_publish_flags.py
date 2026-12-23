#!/usr/bin/env python3
"""أعلام النشر: لكل ملف أسماؤه، والفرق بينهم بيبان في اللوج مش بيفضل مخفي."""
import os
import io
import contextlib
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import build


class FlagBoundaryTests(unittest.TestCase):
    def test_video_policy_reads_custom_settings_only(self):
        from autovideo.pipeline import job as J
        custom = {"upload_yt": False, "upload_facebook": True}
        j = {}
        required = J.delivery_policy(j, custom)
        self.assertEqual(required, {"yt": False, "fb": True, "tt": False, "ig": False})

    def test_no_drift_when_the_files_agree(self):
        self.assertEqual(build.flag_drift({"upload_yt": True}, {"upload_youtube": True}), [])

    def test_drift_is_reported_with_both_names(self):
        drift = build.flag_drift({"upload_yt": True, "upload_facebook": False},
                                 {"upload_youtube": False, "upload_facebook": True})
        self.assertEqual(drift, [("upload_yt", True, "upload_youtube", False),
                                 ("upload_facebook", False, "upload_facebook", True)])

    def test_missing_keys_are_not_drift(self):
        self.assertEqual(build.flag_drift({"upload_yt": True}, {}), [])
        self.assertEqual(build.flag_drift({}, {"upload_youtube": False}), [])

    def test_adhkar_reads_config_json_not_custom(self):
        # الإذكار بياخد العلم من config.json (upload_youtube) مش من custom
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(root, "autovideo", "adhkar", "auto.py"),
                   encoding="utf-8").read()
        self.assertIn('cfg.get("upload_youtube")', src)
        self.assertNotIn('upload_yt"', src)


class FacebookBlockedTests(unittest.TestCase):
    """فيسبوك مقفول: مفيش إعداد خصوصية، فأي رفع معناه بوست عام."""

    CFG = {"fb_page_id": "1", "fb_page_token": "t"}

    def test_the_video_path_refuses_before_touching_the_network(self):
        from autovideo.publish import facebook
        calls = []

        class HTTP(object):
            def post(self, url, **kw):
                calls.append(url)
                raise AssertionError("facebook must not be called at all")

            def get(self, url, **kw):
                calls.append(url)
                raise AssertionError("facebook must not be called at all")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = facebook.upload_facebook({"topic": "t"}, "/tmp/x.mp4", cfg=dict(self.CFG))
        self.assertIsNone(out)
        self.assertEqual(calls, [])
        self.assertIn("FACEBOOK: skipped - this path has no privacy setting", buf.getvalue())

    def test_the_photo_path_refuses_too(self):
        from autovideo.publish import facebook
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = facebook.upload_facebook_photo({"topic": "t"}, "/tmp/x.jpg",
                                                 cfg=dict(self.CFG))
        self.assertIsNone(out)
        self.assertIn("FACEBOOK: skipped", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
