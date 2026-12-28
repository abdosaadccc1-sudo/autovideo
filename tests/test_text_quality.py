"""Report-only Arabic narration QA; no mutation or network access."""
import unittest

import helpers  # noqa: F401

from autovideo.media.text_quality import inspect_scenes


class TextQualityTests(unittest.TestCase):
    def test_clean_scenes_have_no_issues(self):
        report = inspect_scenes([
            {"narration": "مرحبا بكم في قصتنا."},
            {"narration": "سنتعلم اليوم معلومة جديدة."},
        ])
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"], [])

    def test_empty_narration_is_an_error(self):
        report = inspect_scenes([{"narration": "  "}])
        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"][0]["code"], "empty_narration")

    def test_duplicate_detection_ignores_diacritics_and_spacing(self):
        report = inspect_scenes([
            {"narration": "كَتَبَ الولد الدرس"},
            {"narration": "كتب   الولد الدرس"},
        ])
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"][0]["code"], "duplicate_narration")

    def test_replacement_character_is_warning_only(self):
        report = inspect_scenes([{"narration": "نص تالف \ufffd"}])
        self.assertTrue(report["ok"])
        self.assertEqual(report["issues"][0]["severity"], "warning")

    def test_bad_scene_shape_is_reported(self):
        report = inspect_scenes(["not an object"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"][0]["code"], "invalid_scene")

    def test_does_not_mutate_input(self):
        scenes = [{"narration": "النص كما هو"}]
        before = [dict(x) for x in scenes]
        inspect_scenes(scenes)
        self.assertEqual(scenes, before)

    def test_non_list_input_is_reported(self):
        report = inspect_scenes(None)
        self.assertFalse(report["ok"])
        self.assertEqual(report["issues"][0]["code"], "invalid_scenes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
