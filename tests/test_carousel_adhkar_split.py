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


class EveningTextTests(unittest.TestCase):
    """صيغة المساء بتتقرا من القوس نفسه، من غير أي تأليف."""

    def setUp(self):
        from autovideo.adhkar import library
        self.items = library.items(0)["items"]
        self.by_id = {i["id"]: i for i in self.items}

    def _note(self, did):
        return adhkar_split._EVENING_NOTE.search(self.by_id[did]["text"])

    def test_every_evening_text_is_verbatim_from_its_source_note(self):
        for did in adhkar_split._COMPLETE_EVENING:
            text = adhkar_split.evening_text(self.by_id[did])
            self.assertTrue(text, did)
            self.assertIn(text, self._note(did).group(0),
                          "%s: نص المساء مش حرفي من القوس" % did)

    def test_the_complete_evening_dhikr_reaches_the_evening_slot(self):
        got = {i["id"]: i["text"] for i in adhkar_split.for_slot(self.items, 17)}
        for did in adhkar_split._COMPLETE_EVENING:
            self.assertEqual(got.get(did), adhkar_split.evening_text(self.by_id[did]),
                             did)

    def test_the_same_dhikr_keeps_its_morning_text_in_the_morning(self):
        got = {i["id"]: i["text"] for i in adhkar_split.for_slot(self.items, 5)}
        for did in adhkar_split._COMPLETE_EVENING:
            self.assertEqual(got[did],
                             adhkar_split.strip_notes(self.by_id[did]["text"]),
                             did)

    def test_truncated_notes_are_reported_not_invented(self):
        # 3 قوسه جزئين، و6 و7 مقصوصين بـ«...» في المصدر: مفيش نص مساء كامل.
        self.assertEqual(sorted(adhkar_split.unresolved_evening(self.items)),
                         [3, 6, 7])
        got = {i["id"] for i in adhkar_split.for_slot(self.items, 17)}
        for did in adhkar_split.unresolved_evening(self.items):
            self.assertNotIn(did, got)

    def test_a_truncated_note_never_yields_a_text(self):
        item = {"id": 3, "text": "((أصبحنا على فطرة الإسلام)). [وإذا أمسى قال: أمسينا على فطرة الإسلام...]"}
        self.assertIsNone(adhkar_split.evening_text(item))

    def test_an_item_without_a_note_has_no_evening_text(self):
        self.assertIsNone(adhkar_split.evening_text({"id": 4, "text": "((ذكر مشترك))"}))

    def test_the_evening_slot_keeps_more_than_before(self):
        # كان 15 من 24 (الستة اللي ليهم قوس كانوا بيتسقطوا كلهم)، بقى 18.
        self.assertEqual(len(adhkar_split.for_slot(self.items, 17)), 18)

    def test_every_text_from_sunnah_has_its_link(self):
        # كل نص مساء مصدره sunnah.com لازم يكون معاه لينكه.
        for did in adhkar_split.EVENING_SOURCE:
            self.assertIn(did, adhkar_split.EVENING_SOURCE_URL, did)
            self.assertTrue(adhkar_split.EVENING_SOURCE_URL[did].startswith(
                "https://sunnah.com/hisn:"), did)
            self.assertTrue(adhkar_split.EVENING_SOURCE[did].strip(), did)

    def test_the_sunnah_text_reaches_the_evening_slot(self):
        got = {i["id"]: i["text"] for i in adhkar_split.for_slot(self.items, 17)}
        for did, text in adhkar_split.EVENING_SOURCE.items():
            self.assertEqual(got.get(did), text, did)
            self.assertNotIn(did, adhkar_split.unresolved_evening(self.items), did)

    def test_links_only_point_at_texts_we_actually_emit(self):
        # مفيش لينك لذكر مش خارج في المساء، ومفيش لينك لذكر مش في المكتبة.
        got = {i["id"] for i in adhkar_split.for_slot(self.items, 17)}
        for did in adhkar_split.EVENING_SOURCE_URL:
            self.assertIn(did, got, did)
        self.assertIsNone(adhkar_split.source_url({"id": 3, "text": "((ذكر))"}))
        self.assertIsNone(adhkar_split.source_url({"id": 999, "text": "((ذكر))"}))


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
