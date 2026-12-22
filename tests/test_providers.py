#!/usr/bin/env python3
"""media/providers.py: المزودين اللي بيتوصلوا للخط، وstock/commons المنقولين."""
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.media import commons_pick, providers, stock_pick


class StockPickTests(unittest.TestCase):
    def test_words_drop_stop_words(self):
        self.assertEqual(sorted(stock_pick._words("Ancient Great Pyramid of Giza")),
                         ["giza", "great", "pyramid"])

    def test_used_list_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            stock_pick._save_used(d, {"a", "b"})
            self.assertEqual(stock_pick._load_used(d), {"a", "b"})

    def test_missing_used_file_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(stock_pick._load_used(d), set())


class CommonsPickTests(unittest.TestCase):
    def test_licence_filters(self):
        self.assertTrue(commons_pick.OK_LIC.match("CC0"))
        self.assertTrue(commons_pick.OK_LIC.match("public domain"))
        self.assertFalse(commons_pick.OK_LIC.match("all rights reserved"))


class ProviderBuildTests(unittest.TestCase):
    def test_all_four_slots_are_filled(self):
        with tempfile.TemporaryDirectory() as d:
            p = providers.build(cfg={"cf_token": "t", "cf_account": "a"},
                                work=d, scenes=[{"image_prompt": "x"}],
                                topic_en="pyramids")
            for k in ("cf_image", "stock_video", "commons_photo",
                      "ai_shots_fallback"):
                self.assertTrue(callable(p[k]), k)

    def test_stock_and_commons_can_be_turned_off(self):
        with tempfile.TemporaryDirectory() as d:
            p = providers.build(cfg={}, work=d, use_stock=False, use_commons=False)
            self.assertNotIn("stock_video", p)
            self.assertNotIn("commons_photo", p)


if __name__ == "__main__":
    unittest.main(verbosity=2)
