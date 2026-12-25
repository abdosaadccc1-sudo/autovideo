"""القاعدة الصارمة للاقتباس: الاقتباس كله جوه الآية، مش أول ٥ كلمات منها.

القلم ١٧ عدّى على main وهو محرّف، لأن القاعدة القديمة كانت بتقبل أي خمس
كلمات متتالية من الآية. الاقتباس ده أول خمس كلمات فيه صح، والباقي غلط.
"""
import unittest

from autovideo.script import religious
from autovideo.script import quran_corpus

# نفس النص اللي في tests/test_stories_guard.py على claude/stories
BAD = ("قال الله تعالى في سورة القلم الآية 17: "
       "«إنا بلوناهم كما بلونا أصحاب الجنة إذن ليصبرن مصبحين».")


class WholeQuoteTests(unittest.TestCase):
    def setUp(self):
        self.corpus = quran_corpus.load()
        if self.corpus is None:
            self.skipTest("no Quran corpus bundled")

    def test_the_al_qalam_17_misquote_is_refused(self):
        why = religious.verse_mismatch(BAD, self.corpus)
        self.assertTrue(why, "الاقتباس المحرّف عدّى - القاعدة لسه بتقبل بادئة")
        self.assertIn("68:17", why)
        self.assertIn("السطر", why)

    def test_the_refusal_names_the_first_divergent_word(self):
        why = religious.verse_mismatch(BAD, self.corpus)
        self.assertIn("الكلمة", why)
        self.assertIn("المصحف", why)

    def test_a_whole_correct_quote_passes(self):
        ayah = self.corpus.ayah(68, 17)
        if not ayah:
            self.skipTest("68:17 not in corpus")
        good = "قال الله تعالى في سورة القلم الآية 17: «%s»." % ayah
        self.assertEqual(religious.verse_mismatch(good, self.corpus), "")

    def test_a_true_fragment_of_the_ayah_still_passes(self):
        ayah = self.corpus.ayah(68, 17)
        if not ayah:
            self.skipTest("68:17 not in corpus")
        words = ayah.split()
        fragment = " ".join(words[-4:])
        self.assertEqual(
            religious.verse_mismatch(
                "قال الله تعالى في سورة القلم الآية 17: «%s»." % fragment,
                self.corpus), "")

    def test_the_old_five_word_rule_is_gone(self):
        self.assertFalse(hasattr(religious, "MIN_QUOTE_WORDS"),
                         "MIN_QUOTE_WORDS لسه موجود - القاعدة القديمة ماتشالتش")


if __name__ == "__main__":
    unittest.main()
