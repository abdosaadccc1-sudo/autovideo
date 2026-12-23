#!/usr/bin/env python3
"""أعلام النشر: لكل ملف أسماؤه، والفرق بينهم بيبان في اللوج مش بيفضل مخفي."""
import os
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


if __name__ == "__main__":
    unittest.main()
