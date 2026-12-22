#!/usr/bin/env python3
"""media/text.py: تنظيف النص، تطبيعه، ونسبة التشابه اللي بتحمي التشكيل."""
import unittest

import helpers  # noqa: F401

from autovideo.media import text as T


class CleanTests(unittest.TestCase):
    def test_strip_tashkeel(self):
        self.assertEqual(T.strip_tashkeel("كَتَبَ"), "كتب")

    def test_basic_clean_removes_markup_and_dashes(self):
        out = T.basic_clean("**نص** - تاني #وسم 50%")
        self.assertNotIn("*", out)
        self.assertNotIn("#", out)
        self.assertIn("بالمئة", out)
        self.assertIn("،", out)

    def test_tts_text_prefers_the_vocalised_copy(self):
        self.assertEqual(T.tts_text({"narration": "نص", "tts": "نَصّ"}), "نَصّ")
        self.assertEqual(T.tts_text({"narration": "نص"}), "نص")


class RecallTests(unittest.TestCase):
    def test_identical_text_scores_one(self):
        self.assertEqual(T.word_recall("ذهب الولد إلى المدرسة", "ذهب الولد إلى المدرسة"), 1.0)

    def test_added_diacritics_do_not_change_recall(self):
        self.assertEqual(T.word_recall("كتب الولد الدرس", "كَتَبَ الوَلَدُ الدَّرْسَ"), 1.0)

    def test_dropped_words_lower_recall(self):
        self.assertLess(T.word_recall("ذهب الولد إلى المدرسة", "ذهب الولد"), 0.6)

    def test_empty_original_is_one(self):
        self.assertEqual(T.word_recall("", "أي حاجة"), 1.0)


class TashkeelTests(unittest.TestCase):
    def data(self):
        return {"scenes": [{"narration": "ذهب الولد إلى المدرسة"},
                           {"narration": "عاد الأب من العمل"}]}

    def test_good_response_is_accepted(self):
        def gem(prompt):
            return {"scenes": [{"tts": "ذَهَبَ الوَلَدُ إِلَى المَدْرَسَة"},
                               {"tts": "عَادَ الأَبُ مِنَ العَمَل"}]}
        out = T.add_tashkeel(self.data(), gem, mode="full", cfg={})
        self.assertEqual(out["scenes"][0]["tts"], "ذَهَبَ الوَلَدُ إِلَى المَدْرَسَة")

    def test_wrong_length_is_rejected(self):
        out = T.add_tashkeel(self.data(), lambda p: {"scenes": [{"tts": "x"}]},
                             mode="full", cfg={})
        self.assertNotIn("tts", out["scenes"][0])

    def test_text_changed_too_much_is_rejected(self):
        def gem(prompt):
            return {"scenes": [{"tts": "كلام مختلف تماما"}, {"tts": "برضه مختلف"}]}
        out = T.add_tashkeel(self.data(), gem, mode="full", cfg={})
        self.assertNotIn("tts", out["scenes"][0])

    def test_disabled_in_config_does_nothing(self):
        called = []
        out = T.add_tashkeel(self.data(), lambda p: called.append(1), cfg={"tashkeel": False})
        self.assertEqual(called, [])
        self.assertNotIn("tts", out["scenes"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
