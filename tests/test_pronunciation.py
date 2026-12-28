#!/usr/bin/env python3
"""قاموس النطق: المطابقة والحدود، وتطبيقه على نص الـTTS بس.

الحراسة: كلمة جوه كلمة أطول ماتتطابقش، والأطول بيتنفّذ الأول، وملف تالف
بيرجع قاموس فاضي مش استثناء، والقائمة الافتراضية فاضية (يعني السلوك زي ما
هو لحد ما حد يضيف كلمة).
"""
import json
import tempfile
import unittest
from pathlib import Path

import helpers

from autovideo.media import pronunciation as P
from autovideo.media import audio


class LexiconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "pronunciation.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, data):
        Path(self.path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_missing_file_is_noop(self):
        self.assertEqual(P.apply("نص عادي", path=self.path), "نص عادي")

    def test_broken_file_is_noop(self):
        Path(self.path).write_text("{ not json", encoding="utf-8")
        self.assertEqual(P.apply("نص عادي", path=self.path), "نص عادي")

    def test_list_instead_of_dict_is_ignored(self):
        self._write(["كلمة", "تانية"])
        self.assertEqual(P.load(self.path), {})

    def test_basic_replacement(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        self.assertEqual(P.apply("الدنيا غرور", path=self.path), "الدُّنْيَا غرور")

    def test_matches_through_tashkeel(self):
        self._write({"الدنيا": "الدنْيا"})
        self.assertEqual(P.apply("الدُّنْيَا غرور", path=self.path), "الدنْيا غرور")

    def test_whole_word_only(self):
        self._write({"ملك": "مَلِك"})
        self.assertEqual(P.apply("ملكة النحل", path=self.path), "ملكة النحل")
        self.assertEqual(P.apply("ملك الناس", path=self.path), "مَلِك الناس")

    def test_alef_and_hamza_variants_match(self):
        self._write({"الاسلام": "الإسلام"})
        self.assertEqual(P.apply("الإسلام دين", path=self.path), "الإسلام دين")

    def test_longest_key_wins(self):
        self._write({"صلى": "صَلَّى", "صلى الله عليه وسلم": "صلى اللهُ عليه وسلَّم"})
        self.assertEqual(P.apply("صلى الله عليه وسلم", path=self.path),
                         "صلى اللهُ عليه وسلَّم")

    def test_empty_and_self_entries_are_dropped(self):
        self._write({"": "x", "كلمة": "", "نفس": "نفس", "English": "x"})
        self.assertEqual(P.load(self.path), {})

    def test_non_string_values_do_not_crash(self):
        self._write({"كلمة": 5, "تانية": None})
        self.assertEqual(P.load(self.path), {})

    def test_verse_in_brackets_is_untouched(self):
        self._write({"قل": "قُلْ"})
        text = "﴿ قل هو الله أحد ﴾"
        self.assertEqual(P.apply(text, path=self.path), text)

    def test_waqf_mark_marks_the_whole_text_as_protected(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        text = "الدنيا غرور ۖ والآخرة خير"
        self.assertEqual(P.apply(text, path=self.path), text)

    def test_attribution_phrase_protects_the_text(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        text = "قَالَ تَعَالَى: الدنيا متاع"
        self.assertEqual(P.apply(text, path=self.path), text)

    def test_hadith_attribution_protects_the_text(self):
        self._write({"الدين": "الدِّين"})
        text = "رواه البخاري: الدين النصيحة"
        self.assertEqual(P.apply(text, path=self.path), text)

    def test_protected_detector(self):
        self.assertTrue(P.protected("﴿قل هو الله أحد﴾"))
        self.assertTrue(P.protected("قال رسول الله"))
        self.assertFalse(P.protected("الدنيا غرور"))
        self.assertFalse(P.protected(""))

    def test_tts_normalizer_uses_the_lexicon(self):
        self._write({"بسم": "بِسْمِ"})
        orig = P.LEXICON_FILE
        P.LEXICON_FILE = self.path
        try:
            out = audio.normalize_for_tts("بسم الله")
        finally:
            P.LEXICON_FILE = orig
        self.assertEqual(out, "بِسْمِ الله")

    def test_tts_normalizer_without_lexicon_is_unchanged(self):
        orig = P.LEXICON_FILE
        P.LEXICON_FILE = self.path        # الملف مش موجود
        try:
            out = audio.normalize_for_tts("بسم الله 123")
        finally:
            P.LEXICON_FILE = orig
        self.assertIn("بسم الله", out)
        self.assertNotIn("123", out)      # الأرقام لسه بتتحول حروف


if __name__ == "__main__":
    unittest.main()
