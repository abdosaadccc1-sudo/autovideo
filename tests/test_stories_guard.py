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
GOOD = "قال الله تعالى في سورة القلم الآية 17: «إنا بلوناهم كما بلونا أصحاب الجنة إذ أقسموا ليصرمنها مصبحين»."


class StrictVerseTest(unittest.TestCase):
    def test_bad_quote_is_blocked(self):
        res = guard.check_quote(BAD)
        self.assertIsNotNone(res)
        kind, ref, ok, why = res
        self.assertEqual(kind, "verse")
        self.assertFalse(ok, "الاقتباس المصوغ لازم يترفض")
        self.assertIn("17", ref)

    def test_correct_wording_passes(self):
        from autovideo.script import quran_corpus
        if quran_corpus.load() is None:
            self.skipTest("no Quran corpus in this environment")
        res = guard.check_quote(GOOD)
        self.assertIsNotNone(res)
        self.assertTrue(res[2], res[3])

    def test_wrong_ayah_number_is_blocked(self):
        from autovideo.script import quran_corpus
        if quran_corpus.load() is None:
            self.skipTest("no Quran corpus in this environment")
        # نفس اللفظ الصحيح بس منسوب لآية تانية
        res = guard.check_quote(GOOD.replace("17", "18"))
        self.assertFalse(res[2])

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
