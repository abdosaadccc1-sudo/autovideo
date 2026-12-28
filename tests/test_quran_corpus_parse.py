#!/usr/bin/env python3
"""quran_corpus: البسملة الملزوقة في أول آية، والحارس لسه بيرفض الغلط.

ملف Tanzil بيحط «بسم الله الرحمن الرحيم» جوّه الآية 1 من كل سورة. الحارس كان
بيقارن اقتباس «إنا أعطيناك الكوثر» بنص بيبدأ بالبسملة، فيرفض اقتباسًا صحيحًا
لأول آية في أي سورة. الاختبارات دي بتتأكد إن الفصل حصل، وإن الحارس لسه بيرفض
آية غلط بكلمة واحدة.
"""
import os
import unittest

import helpers  # noqa: F401

from autovideo.script import quran_corpus, religious

SAMPLE = (
    "1|1|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ\n"
    "2|1|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ الٓمٓ\n"
    "2|2|ذَٰلِكَ ٱلْكِتَٰبُ لَا رَيْبَ\n"
    "9|1|بَرَآءَةٌ مِّنَ ٱللَّهِ وَرَسُولِهِۦٓ\n"
    "108|1|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ إِنَّآ أَعْطَيْنَٰكَ ٱلْكَوْثَرَ\n"
    "108|2|فَصَلِّ لِرَبِّكَ وَٱنْحَرْ\n"
    "112|1|قُلْ هُوَ ٱللَّهُ أَحَدٌ\n"
)

# آية 1 من سورة الإخلاص: أول آية وعليها البسملة في ملف Tanzil، ومن غير
# ألف خنجرية، فبتتقارن بنفس الشكل اللي بيتكتب في السكربت.
AYAH_QUOTE = "قال تعالى: ﴿قل هو الله أحد﴾ سورة الإخلاص 1."


def sample_corpus():
    """كوربس من النص المصطنع فوق: من غير نت ولا ملفات."""
    ayat = quran_corpus._parse_text(SAMPLE.encode("utf-8"))
    suras = {1: {"name": "الفاتحة", "ayas": 7},
             2: {"name": "البقرة", "ayas": 286},
             9: {"name": "التوبة", "ayas": 129},
             108: {"name": "الكوثر", "ayas": 3},
             112: {"name": "الإخلاص", "ayas": 4}}
    return quran_corpus.Corpus(ayat, suras)


class BasmalaSplitTests(unittest.TestCase):
    def test_the_basmala_is_split_off_the_first_verse(self):
        ayat = quran_corpus._parse_text(SAMPLE.encode("utf-8"))
        self.assertEqual(quran_corpus.plain(ayat[(2, 1)]), "الم")
        # الشكل العثماني بيكتبها بألف خنجرية («أَعْطَيْنَٰكَ»)، فالمتوقع بعد
        # التجريد «اعطينك». مطابقة الشكلين دي شغل PR #60، مش شغل الفصل ده.
        self.assertEqual(quran_corpus.plain(ayat[(108, 1)]),
                         "انا اعطينك الكوثر")

    def test_al_fatiha_keeps_its_basmala(self):
        ayat = quran_corpus._parse_text(SAMPLE.encode("utf-8"))
        self.assertEqual(quran_corpus.plain(ayat[(1, 1)]),
                         quran_corpus.plain(quran_corpus.BASMALA))

    def test_at_tawbah_is_untouched(self):
        ayat = quran_corpus._parse_text(SAMPLE.encode("utf-8"))
        self.assertTrue(quran_corpus.plain(ayat[(9, 1)]).startswith("براءه"))

    def test_a_verse_that_only_looks_like_the_basmala_is_kept(self):
        # مش أول آية: مفيش فصل حتى لو النص بيبدأ بنفس الكلمات
        ayat = quran_corpus._parse_text(
            ("2|3|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ وبعدها كلام\n").encode("utf-8"))
        self.assertIn("وبعدها", quran_corpus.plain(ayat[(2, 3)]))

    def test_the_parse_keeps_the_ayah_count_and_the_self_test(self):
        path = os.path.join(quran_corpus.cache_dir(), quran_corpus.TEXT_FILE)
        if not os.path.isfile(path):
            self.skipTest("مفيش نسخة محلية من نص القرآن")
        with open(path, "rb") as f:
            ayat = quran_corpus._parse_text(f.read())
        self.assertEqual(len(ayat), quran_corpus.AYA_COUNT)
        self.assertEqual(quran_corpus._self_test(
            ayat, {i: {"name": "", "ayas": 1} for i in range(1, 115)}), "")


class GuardStillRejectsTests(unittest.TestCase):
    """الفصل مايضعّفش الحارس: الغلط لسه بيترفض."""

    def test_a_correct_first_verse_passes(self):
        self.assertEqual(religious.verse_mismatch(AYAH_QUOTE, sample_corpus()), "")

    def test_one_wrong_word_is_still_rejected(self):
        bad = "قال تعالى: ﴿قل هو الله اثنان﴾ سورة الإخلاص 1."
        why = religious.verse_mismatch(bad, sample_corpus())
        self.assertTrue(why, "كلمة غلط لازم تترفض")
        self.assertIn("اثنان", why)

    def test_a_quote_from_another_verse_is_still_rejected(self):
        # نص الآية 2 مقتبس على إنه الآية 1
        bad = "قال تعالى: ﴿فصل لربك وانحر﴾ سورة الكوثر 1."
        self.assertTrue(religious.verse_mismatch(bad, sample_corpus()))

    def test_a_missing_ayah_is_still_rejected(self):
        bad = "قال تعالى: ﴿إنا أعطيناك الكوثر﴾ سورة الكوثر 3."
        self.assertTrue(religious.verse_mismatch(bad, sample_corpus()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
