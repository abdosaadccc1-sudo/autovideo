#!/usr/bin/env python3
"""قاموس النطق: المطابقة والحدود، والنوع المسموح، وتطبيقه على نص الـTTS بس.

الحراسة: كلمة جوه كلمة أطول ماتتطابقش، والأطول بيتنفّذ الأول، وملف تالف
بيرجع قاموس فاضي مش استثناء، والقائمة الافتراضية فاضية.

والأهم: القاموس للسرد العام بس. نفس المفتاح جوه نص أذكار أو قرآن (من غير أي
علامة أو قوس) لازم يعدي زي ما هو بالحرف، والنوع المجهول أو الغايب = منع.
"""
import json
import tempfile
import unittest
from pathlib import Path

import helpers

from autovideo.media import pronunciation as P
from autovideo.media import audio

VIDEO = "video@08:30"
STORY = "story@20:00"
ADHKAR = "adhkar@17:30"
QURAN = "quran@06:30"


class LexiconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "pronunciation.json")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, data):
        Path(self.path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def _apply(self, text, kind=VIDEO):
        return P.apply(text, path=self.path, kind=kind)

    # ---------- الملف ----------

    def test_missing_file_is_noop(self):
        self.assertEqual(self._apply("نص عادي"), "نص عادي")

    def test_broken_file_is_noop(self):
        Path(self.path).write_text("{ not json", encoding="utf-8")
        self.assertEqual(self._apply("نص عادي"), "نص عادي")

    def test_list_instead_of_dict_is_ignored(self):
        self._write(["كلمة", "تانية"])
        self.assertEqual(P.load(self.path), {})

    def test_empty_and_self_entries_are_dropped(self):
        self._write({"": "x", "كلمة": "", "نفس": "نفس", "English": "x"})
        self.assertEqual(P.load(self.path), {})

    def test_non_string_values_do_not_crash(self):
        self._write({"كلمة": 5, "تانية": None})
        self.assertEqual(P.load(self.path), {})

    # ---------- المطابقة ----------

    def test_basic_replacement(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        self.assertEqual(self._apply("الدنيا غرور"), "الدُّنْيَا غرور")

    def test_matches_through_tashkeel(self):
        self._write({"الدنيا": "الدنْيا"})
        self.assertEqual(self._apply("الدُّنْيَا غرور"), "الدنْيا غرور")

    def test_whole_word_only(self):
        self._write({"ملك": "مَلِك"})
        self.assertEqual(self._apply("ملكة النحل"), "ملكة النحل")
        self.assertEqual(self._apply("ملك الناس"), "مَلِك الناس")

    def test_alef_and_hamza_variants_match(self):
        self._write({"الاسلام": "الإسلام"})
        self.assertEqual(self._apply("الإسلام دين"), "الإسلام دين")

    def test_longest_key_wins(self):
        self._write({"صلى": "صَلَّى", "صلى الله عليه وسلم": "صلى اللهُ عليه وسلَّم"})
        self.assertEqual(self._apply("صلى الله عليه وسلم"), "صلى اللهُ عليه وسلَّم")

    # ---------- النوع المسموح ----------

    def test_allowed_kinds(self):
        self.assertTrue(P.allowed(VIDEO))
        self.assertTrue(P.allowed(STORY))
        self.assertTrue(P.allowed("stories"))
        self.assertFalse(P.allowed(ADHKAR))
        self.assertFalse(P.allowed(QURAN))
        self.assertFalse(P.allowed(None))
        self.assertFalse(P.allowed(""))

    def test_adhkar_text_without_markers_is_untouched(self):
        # ذكر عادي: مفيش قوس قرآني ولا صيغة إسناد، والنوع لوحده هو الحارس
        self._write({"الدنيا": "الدُّنْيَا"})
        text = "اللهم إني أسألك خير الدنيا والآخرة"
        self.assertEqual(self._apply(text, kind=ADHKAR), text)

    def test_quran_text_without_markers_is_untouched(self):
        self._write({"قل": "قُلْ"})
        text = "قل هو الله أحد"
        self.assertEqual(self._apply(text, kind=QURAN), text)

    def test_unknown_or_missing_kind_is_untouched(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        self.assertEqual(self._apply("الدنيا غرور", kind=None), "الدنيا غرور")
        self.assertEqual(self._apply("الدنيا غرور", kind="something_new"), "الدنيا غرور")

    def test_story_narration_is_allowed(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        self.assertEqual(self._apply("الدنيا غرور", kind=STORY), "الدُّنْيَا غرور")

    # ---------- النص المقدّس ----------

    def test_verse_in_brackets_is_untouched(self):
        self._write({"قل": "قُلْ"})
        text = "﴿ قل هو الله أحد ﴾"
        self.assertEqual(self._apply(text), text)

    def test_waqf_mark_marks_the_whole_text_as_protected(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        text = "الدنيا غرور ۖ والآخرة خير"
        self.assertEqual(self._apply(text), text)

    def test_attribution_phrase_protects_the_text(self):
        self._write({"الدنيا": "الدُّنْيَا"})
        text = "قَالَ تَعَالَى: الدنيا متاع"
        self.assertEqual(self._apply(text), text)

    def test_hadith_attribution_protects_the_text(self):
        self._write({"الدين": "الدِّين"})
        text = "رواه البخاري: الدين النصيحة"
        self.assertEqual(self._apply(text), text)

    def test_protected_detector(self):
        self.assertTrue(P.protected("﴿قل هو الله أحد﴾"))
        self.assertTrue(P.protected("قال رسول الله"))
        self.assertFalse(P.protected("الدنيا غرور"))
        self.assertFalse(P.protected(""))

    # ---------- الوصل بالـTTS ----------

    def test_tts_normalizer_uses_the_lexicon(self):
        self._write({"بسم": "بِسْمِ"})
        orig = P.LEXICON_FILE
        P.LEXICON_FILE = self.path
        try:
            out = audio.normalize_for_tts("بسم الله", kind=VIDEO)
        finally:
            P.LEXICON_FILE = orig
        self.assertEqual(out, "بِسْمِ الله")

    def test_tts_normalizer_skips_adhkar(self):
        self._write({"بسم": "بِسْمِ"})
        orig = P.LEXICON_FILE
        P.LEXICON_FILE = self.path
        try:
            out = audio.normalize_for_tts("بسم الله", kind=ADHKAR)
        finally:
            P.LEXICON_FILE = orig
        self.assertEqual(out, "بسم الله")

    def test_tts_normalizer_without_lexicon_is_unchanged(self):
        orig = P.LEXICON_FILE
        P.LEXICON_FILE = self.path        # الملف مش موجود
        try:
            out = audio.normalize_for_tts("بسم الله 123", kind=VIDEO)
        finally:
            P.LEXICON_FILE = orig
        self.assertIn("بسم الله", out)
        self.assertNotIn("123", out)      # الأرقام لسه بتتحول حروف


if __name__ == "__main__":
    unittest.main()
