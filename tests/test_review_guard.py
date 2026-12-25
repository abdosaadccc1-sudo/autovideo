"""حراسة النشر: سطور التدقيق اللي فيها removed/softened لازم تتحوّل رفض.

الاختبارات دي بتغطي الحالة اللي كانت هتضيّع فلاج: لوج الـCI بيبدأ بطابع وقت،
فالسطر بيطلع "2026-...Z  - low removed صفية" مش "- low removed صفية". لو
الحراسة ما قرأتش السطر ده، النشر بيعدّي ساكت - وده أسوأ فشل ممكن يحصل هنا.
"""
import unittest

from autovideo.script import review_only

LOG = """Fact-check2: 21 claims, 16 low
 - low removed صفية
 - low removed حجر البازلت
 - medium softened الرحى النبوية
"""

CI_LOG = """2026-12-25T12:28:32.3133959Z Fact-check2: 21 claims, 16 low
2026-12-25T12:28:32.3133959Z  - low removed صفية
2026-12-25T12:28:32.3133959Z  - low removed حجر البازلت
2026-12-25T12:28:32.3133959Z  - medium softened الرحى النبوية
"""

NARRATION = ["بدأنا بحجر البازلت", "ثم صفية بنت حيي مع الرحى النبوية"]


class FlagTests(unittest.TestCase):
    def test_it_reads_the_plain_log(self):
        self.assertEqual(review_only.flagged_from_log(LOG),
                         ["صفية", "حجر البازلت", "الرحى النبوية"])

    def test_it_reads_a_line_that_carries_a_ci_timestamp(self):
        self.assertEqual(review_only.flagged_from_log(CI_LOG),
                         ["صفية", "حجر البازلت", "الرحى النبوية"])

    def test_only_claims_still_in_the_narration_are_flagged(self):
        flags = review_only.flagged_claims(CI_LOG, NARRATION, NARRATION)
        self.assertIn("صفية", flags)
        self.assertIn("الرحى النبوية", flags)

    def test_a_claim_that_is_no_longer_in_the_text_is_not_flagged(self):
        flags = review_only.flagged_claims(CI_LOG, ["حجر البازلت"], ["حجر البازلت"])
        self.assertNotIn("صفية", flags)


class GuardLineTests(unittest.TestCase):
    def test_it_names_the_count_and_the_top_claim(self):
        line = review_only.guard_line(["صفية", "حجر البازلت"])
        self.assertIn("2 flagged claim(s)", line)
        self.assertIn("صفية", line)
        self.assertIn("refused", line)

    def test_no_audit_is_a_refusal_not_a_clear(self):
        line = review_only.guard_line([], "no provider returned a usable audit")
        self.assertIn("no usable audit", line)
        self.assertIn("refused", line)
        self.assertNotIn("clear", line)

    def test_clear_needs_an_audit_and_no_flags(self):
        self.assertIn("clear", review_only.guard_line([]))


if __name__ == "__main__":
    unittest.main()
