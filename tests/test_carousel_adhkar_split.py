"""أذكار الصبح مش أذكار المساء: الصيغة والترتيب بيتغيروا بالساعة."""
import unittest

from autovideo.carousel import adhkar_split

SHARED = {"text": "((اللهم أنت ربي لا إله إلا أنت)) (سيد الاستغفار)", "count": "1"}
MORNING_NOTE = {"text": "((اللهم بك أصبحنا وبك أمسينا)). [وإذا أمسى قال: اللهم بك أمسينا وبك أصبحنا.]",
                "count": "1"}
MORNING_ONLY = {"text": "((اللهم إني أسألك علما نافعا)) (إذا أصبح)", "count": "1"}
EVENING_ONLY = {"text": "((أعوذ بكلمات الله التامات من شر ما خلق)) (ثلاث مرات إذا أمسى)",
                "count": "3"}
ITEMS = [SHARED, MORNING_NOTE, MORNING_ONLY, EVENING_ONLY]


class SplitTests(unittest.TestCase):
    def test_evening_notes_never_reach_a_slide(self):
        for hour in (5, 17):
            for it in adhkar_split.for_slot(ITEMS, hour):
                self.assertNotIn("[", it["text"], hour)

    def test_morning_drops_the_evening_only_dhikr(self):
        texts = [i["text"] for i in adhkar_split.for_slot(ITEMS, 5)]
        self.assertFalse(any("إذا أمسى" in t for t in texts))

    def test_evening_drops_the_morning_wording(self):
        texts = [i["text"] for i in adhkar_split.for_slot(ITEMS, 17)]
        self.assertFalse(any("أصبح" in t for t in texts))

    def test_the_shared_dhikr_stays_in_both(self):
        # الصبح: المشترك + اللي بصيغة الصبح. المساء: المشترك + اللي بصيغة المساء.
        self.assertEqual(len(adhkar_split.for_slot(ITEMS, 5)), 3)
        self.assertEqual(len(adhkar_split.for_slot(ITEMS, 17)), 2)
        for hour in (5, 17):
            self.assertTrue(any("سيد الاستغفار" in i["text"]
                                for i in adhkar_split.for_slot(ITEMS, hour)))

    def test_the_two_slots_start_from_different_items(self):
        items = [{"text": "ذكر %d" % i, "count": "1"} for i in range(8)]
        morning = [i["text"] for i in adhkar_split.for_slot(items, 5)][:3]
        evening = [i["text"] for i in adhkar_split.for_slot(items, 17)][:3]
        self.assertNotEqual(morning, evening)

    def test_an_empty_pool_stays_empty(self):
        self.assertEqual(adhkar_split.for_slot([], 5), [])
