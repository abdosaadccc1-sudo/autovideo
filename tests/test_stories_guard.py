"""اختبارات الحارس الصارم: الاقتباس لازم يطابق النص بالكامل مش أوله."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from autovideo.stories import guard

# الاقتباس اللي عدّى غلط في تشغيل 25 ديسمبر: أول خمس كلمات صح والباقي مصوغ
BAD = "قال الله تعالى في سورة القلم الآية 17: «إنا بلوناهم كما بلونا أصحاب الجنة إذن ليصبرن مصبحين»."
def _good_sentence():
    """اللفظ الصحيح: بناخده من الكوربس نفسه عشان الاختبار مايعتمدش على إملاء أنا كتبته."""
    from autovideo.script import quran_corpus
    corpus = quran_corpus.load()
    if corpus is None:
        return None
    ayah = corpus.ayah(68, 17)
    if not ayah:
        return None
    return "قال الله تعالى في سورة القلم الآية 17: «%s»." % ayah


GOOD = None


class StrictVerseTest(unittest.TestCase):
    def test_bad_quote_is_blocked(self):
        res = guard.check_quote(BAD)
        self.assertIsNotNone(res)
        kind, ref, ok, why = res
        self.assertEqual(kind, "verse")
        self.assertFalse(ok, "الاقتباس المصوغ لازم يترفض")
        self.assertIn("17", ref)

    def test_correct_wording_passes(self):
        good = _good_sentence()
        if not good:
            self.skipTest("no Quran corpus in this environment")
        res = guard.check_quote(good)
        self.assertIsNotNone(res)
        self.assertTrue(res[2], res[3])

    def test_wrong_ayah_number_is_blocked(self):
        good = _good_sentence()
        if not good:
            self.skipTest("no Quran corpus in this environment")
        # نفس اللفظ الصحيح بس منسوب لآية تانية
        res = guard.check_quote(good.replace("17", "18"))
        self.assertFalse(res[2], res[3])

    def test_unreferenced_verse_names_the_problem(self):
        from autovideo.script import quran_corpus
        corpus = quran_corpus.load()
        if corpus is None:
            self.skipTest("no Quran corpus in this environment")
        ayah = corpus.ayah(68, 26)
        if not ayah:
            self.skipTest("68:26 not in corpus")
        res = guard.check_quote("قالوا «%s» من شدة ما رأوا." % ayah)
        self.assertIsNotNone(res)
        self.assertFalse(res[2])
        self.assertIn("بلا مرجع", res[3])

    def test_no_quote_is_ignored(self):
        self.assertIsNone(guard.check_quote("كان في بني إسرائيل ثلاثة رجال."))


class AuditTest(unittest.TestCase):
    def test_audit_blocks_and_reports(self):
        seen = []
        issues = guard.audit([BAD, "سطر عادي بدون اقتباس."], cfg={}, log=seen.append)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["kind"], "verse")
        self.assertTrue(any("GUARD VERSES" in s for s in seen))


if __name__ == "__main__":
    unittest.main()
