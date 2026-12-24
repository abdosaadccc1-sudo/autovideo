#!/usr/bin/env python3
"""إعدادات المقاطع: القيم الافتراضية، التصحيح، وحد إنستجرام.

أي رقم غلط في config.json مايكسرش البناء: بيتظبط على أقرب قيمة مسموحة.
"""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.clips.config import (DEFAULTS, MAX_CLIPS, MIN_CLIPS, from_config,
                                    ig_clips_enabled, ig_max_seconds)
from autovideo.clips.render import reel_clip


class DefaultsTests(unittest.TestCase):
    def test_the_defaults_give_three_to_five_clips_of_15_to_45_seconds(self):
        cc = from_config({})
        self.assertGreaterEqual(cc.count, MIN_CLIPS)
        self.assertLessEqual(cc.count, MAX_CLIPS)
        self.assertEqual(cc.min_seconds, 15.0)
        self.assertEqual(cc.max_seconds, 45.0)
        self.assertEqual((cc.width, cc.height), (1080, 1920))

    def test_a_missing_config_is_the_same_as_an_empty_one(self):
        self.assertEqual(from_config(None), from_config({}))

    def test_every_key_in_the_defaults_is_used(self):
        cc = from_config({})
        for key in DEFAULTS:
            self.assertTrue(hasattr(cc, key.replace("clip_", "").replace("clips_", ""))
                            or key in ("clips_enabled", "ig_max_seconds", "clip_preset",
                                       "ig_clips_enabled"),
                            "مفتاح مش مستخدم: %s" % key)


class ClampTests(unittest.TestCase):
    def test_a_huge_clip_count_is_capped(self):
        self.assertEqual(from_config({"clip_count": 99}).count, MAX_CLIPS)
        self.assertEqual(from_config({"clip_count": 1}).count, MIN_CLIPS)

    def test_a_target_outside_the_limits_is_pulled_inside(self):
        cc = from_config({"clip_target_seconds": 300, "clip_max_seconds": 40})
        self.assertLessEqual(cc.target_seconds, cc.max_seconds)
        self.assertGreaterEqual(cc.target_seconds, cc.min_seconds)

    def test_a_max_below_the_min_is_fixed(self):
        cc = from_config({"clip_min_seconds": 30, "clip_max_seconds": 20})
        self.assertGreater(cc.max_seconds, cc.min_seconds)

    def test_garbage_values_fall_back_to_the_default(self):
        cc = from_config({"clip_min_seconds": "كتير", "clip_crf": None,
                          "clip_count": "أربعة"})
        self.assertEqual(cc.min_seconds, 15.0)
        self.assertEqual(cc.crf, DEFAULTS["clip_crf"])
        self.assertEqual(cc.count, DEFAULTS["clip_count"])

    def test_the_crop_of_the_old_caption_band_stays_sane(self):
        self.assertGreaterEqual(from_config({"clip_crop_bottom_pct": -1}).crop_bottom_pct, 0.0)
        self.assertLessEqual(from_config({"clip_crop_bottom_pct": 9}).crop_bottom_pct, 0.4)


class InstagramLimitTests(unittest.TestCase):
    def test_the_default_limit_is_sixty_seconds(self):
        self.assertEqual(ig_max_seconds({}), 60)
        self.assertEqual(ig_max_seconds(None), 60)

    def test_the_limit_can_be_raised_from_the_config(self):
        self.assertEqual(ig_max_seconds({"ig_max_seconds": 90}), 90)

    def test_publishing_a_clip_to_instagram_is_off_by_default(self):
        self.assertFalse(ig_clips_enabled({}))
        self.assertFalse(ig_clips_enabled(None))
        self.assertFalse(ig_clips_enabled({"ig_clips_enabled": "لا"}))

    def test_the_flag_can_be_turned_on(self):
        self.assertTrue(ig_clips_enabled({"ig_clips_enabled": True}))
        self.assertTrue(ig_clips_enabled({"ig_clips_enabled": "true"}))

    def test_a_nonsense_limit_falls_back_to_sixty(self):
        self.assertEqual(ig_max_seconds({"ig_max_seconds": "بلا"}), 60)

    def test_a_short_enough_clip_is_picked_for_the_reel(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "clip_01.mp4")
            long_one = os.path.join(d, "clip_02.mp4")
            for p in (good, long_one):
                with open(p, "wb") as f:
                    f.write(b"x" * 20000)
            job = {"clips": [{"path": os.path.join(d, "missing.mp4"), "seconds": 20},
                             {"path": long_one, "seconds": 80},
                             {"path": good, "seconds": 28.5}]}
            picked = reel_clip(job, 60)
            self.assertEqual(picked["path"], good)
            self.assertAlmostEqual(picked["seconds"], 28.5)

    def test_no_clips_means_the_old_skip_still_applies(self):
        self.assertIsNone(reel_clip({}, 60))
        self.assertIsNone(reel_clip({"clips": []}, 60))
        self.assertIsNone(reel_clip({"clips": [{"path": "", "seconds": 10}]}, 60))


if __name__ == "__main__":
    unittest.main()
