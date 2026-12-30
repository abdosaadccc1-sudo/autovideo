"""ثقوب بوابة المراجعة الدينية (٣٠ ديسمبر ٢٠٢٦).

سكربت فقهي عدّى البوابة وهو فيه:
1. نسبة لصحابي بدون مصدر: «رُوِيَ عَنْ أَبِي هُرَيْرَةَ فِي المَبَاسِطِ الفِقْهِيَّةِ…».
2. أحكام قاطعة: «بلا شك»، «بلا تردد»، «تماماً»، «الحكم»، «القاعدة الفقهية».
3. أفعال نقل مش متغطية: «ثبت في»، «ورد في»، «جاء في».
4. `sources` فاضي لسكربت فيه نسبة/حكم.

كل تست هنا بيفشل على الكود القديم، وبيعدّي بعد الإصلاح.
"""
import unittest

from autovideo.script import religious


def _script(text, sources=None):
    d = {"title": "عنوان", "description": "وصف",
         "scenes": [{"narration": text}]}
    if sources is not None:
        d["sources"] = sources
    return d


class AttributionHoleTest(unittest.TestCase):
    def test_a_companion_attribution_without_a_source_is_caught(self):
        text = "رُوِيَ عَنْ أَبِي هُرَيْرَةَ فِي المَبَاسِطِ الفِقْهِيَّةِ أَنَّ الصَّلَاةَ تَبْطُلُ."
        kinds = [i["kind"] for i in religious.violations(_script(text))]
        self.assertIn("attribution", kinds)

    def test_a_companion_attribution_with_a_real_citation_is_not_flagged_as_attribution(self):
        # لما المصدر مذكور بالاسم، النسبة مش هي المشكلة (النص نفسه بيتحقق
        # من قايمة المقبول، فممكن يطلع hadith_unverified — وده مش المطلوب هنا).
        text = ("رَوَاهُ البُخَارِيُّ عَنْ أَبِي هُرَيْرَةَ أَنَّ رَسُولَ اللَّهِ ﷺ "
                "قَالَ: مَنْ كَانَ يُؤْمِنُ بِاللَّهِ فَلْيَقُلْ خَيْراً.")
        kinds = [i["kind"] for i in religious.violations(_script(text))]
        self.assertNotIn("attribution", kinds)


class RulingHoleTest(unittest.TestCase):
    def test_absolute_wording_is_caught(self):
        for text in ("الحكم بلا شك أن هذا الفعل جائز.",
                     "هذا هو الحكم القاطع في المسألة.",
                     "القاعدة الفقهية أن كل شرط باطل.",
                     "هذا تماماً ما عليه أهل العلم."):
            kinds = [i["kind"] for i in religious.violations(_script(text))]
            self.assertIn("ruling", kinds, text)


class TransferVerbHoleTest(unittest.TestCase):
    def test_transfer_verbs_require_a_source(self):
        for text in ("ثبت في السنة أن صلاة الجماعة واجبة.",
                     "ورد في الحديث أن الوضوء شرط.",
                     "جاء في الأثر أن الصبر نصف الإيمان."):
            kinds = [i["kind"] for i in religious.violations(_script(text))]
            self.assertTrue(kinds, text)


class SourcesGateTest(unittest.TestCase):
    def test_a_ruling_with_empty_sources_is_rejected_outright(self):
        data = _script("الحكم بلا شك أن هذا الفعل جائز.", sources=[])
        self.assertTrue(religious.sources_problem(data))
        with self.assertRaises(Exception):
            religious.verify_or_raise(data, cfg={"religious_guard": True})

    def test_a_ruling_with_sources_is_not_rejected_by_the_sources_gate(self):
        data = _script("الحكم بلا شك أن هذا الفعل جائز.",
                       sources=["https://example.org/fiqh"])
        self.assertEqual(religious.sources_problem(data), "")

    def test_a_plain_story_without_sources_passes_the_gate(self):
        data = _script("خرج التاجر من بيته عند الفجر ومشى إلى السوق.")
        self.assertEqual(religious.sources_problem(data), "")

    def test_check_and_fix_refuses_before_trying_to_correct(self):
        data = _script("رُوِيَ عَنْ أَبِي هُرَيْرَةَ أَنَّ الصَّلَاةَ تَبْطُلُ.", sources=[])
        called = []

        def gemini(_prompt):
            called.append(1)
            return {"scenes": [{"narration": "نص بديل"}]}

        with self.assertRaises(Exception):
            religious.check_and_fix(data, gemini, cfg={"religious_guard": True},
                                    log=lambda *_: None)
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
