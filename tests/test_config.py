#!/usr/bin/env python3
"""config.json: المسارات، وأسماء المفاتيح اللي ليها أكتر من اسم."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401  (بيظبط sys.path)

from autovideo import config


class LoadTests(unittest.TestCase):
    def test_missing_file_is_empty_dict(self):
        self.assertEqual(config.load("/nonexistent/config.json"), {})

    def test_corrupt_file_raises(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("{broken")
            with self.assertRaises(ValueError):
                config.load(p)

    def test_non_object_raises(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump([1, 2], f)
            with self.assertRaises(ValueError):
                config.load(p)

    def test_require_refuses_empty_config(self):
        from autovideo.errors import PermanentError
        with self.assertRaises(PermanentError):
            config.require({})


class AliasTests(unittest.TestCase):
    def test_page_token_prefers_fb_page_token(self):
        self.assertEqual(config.page_token({"fb_page_token": "NEW", "page_token": "OLD"}), "NEW")

    def test_page_token_accepts_old_name(self):
        self.assertEqual(config.page_token({"page_token": "OLD"}), "OLD")

    def test_page_token_absent(self):
        self.assertIsNone(config.page_token({}))

    def test_page_id_alias(self):
        self.assertEqual(config.page_id({"fb_page_id": "1"}), "1")
        self.assertEqual(config.page_id({"page_id": "2"}), "2")

    def test_ig_api_version_default_and_prefix(self):
        self.assertEqual(config.ig_api_version({}), config.DEFAULT_IG_API_VERSION)
        self.assertEqual(config.ig_api_version({"ig_api_version": "20.0"}), "v20.0")
        self.assertEqual(config.ig_api_version({"ig_api_version": "v19.0"}), "v19.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
