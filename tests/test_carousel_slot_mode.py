"""نوع الكاروسيل من الساعة + الحارس لكل نوع مش لكل يوم."""
import unittest
from datetime import datetime

from autovideo.carousel import auto, publish_dupe


class SlotModeTests(unittest.TestCase):
    def _at(self, hour):
        return auto.slot_mode(datetime(2026, 12, 28, hour, 30))

    def test_morning_and_evening_are_adhkar_morning_category(self):
        self.assertEqual(self._at(5), ("adhkar", 0))
        self.assertEqual(self._at(17), ("adhkar", 0))

    def test_night_is_adhkar_sleep_category(self):
        self.assertEqual(self._at(22), ("adhkar", 1))

    def test_the_verse_slot_stays_verse(self):
        self.assertEqual(self._at(15), ("verse", None))

    def test_other_hours_are_verse(self):
        for h in (0, 9, 12, 20):
            self.assertEqual(self._at(h), ("verse", None), h)


class SlotHourInputTests(unittest.TestCase):
    """الساعة تيجي من السلوت، مش من وقت بدء التشغيل.

    الباگ: تشغيل سلوت 17:00 اتأخر في طابور جيت هاب وبدأ 18:05، فالساعة
    الحالية (18) حوّلت النوع لآية، والماركر بقى #وقفة_مع_آية_18 فحارس
    التكرار ميلاقيش بوست النهاردة. الساعة الصح هي ساعة السلوت (17).
    """

    LATE = datetime(2026, 12, 28, 18, 5)

    def test_a_late_run_keeps_the_slot_type(self):
        self.assertEqual(auto.slot_mode(self.LATE, slot_hour=17), ("adhkar", 0))

    def test_a_late_run_keeps_the_slot_marker(self):
        self.assertEqual(auto.slot_marker(self.LATE, slot_hour="17"), "#أذكار_17")

    def test_the_input_accepts_hh_mm(self):
        self.assertEqual(auto.slot_mode(self.LATE, slot_hour="17:00"), ("adhkar", 0))

    def test_the_verse_slot_keeps_its_own_hour(self):
        self.assertEqual(auto.slot_mode(self.LATE, slot_hour=15), ("verse", None))
        self.assertEqual(auto.slot_marker(self.LATE, slot_hour=15),
                         "#وقفة_مع_آية_15")

    def test_without_the_input_the_run_hour_is_the_fallback(self):
        self.assertEqual(auto.slot_mode(self.LATE), ("verse", None))
        self.assertEqual(auto.slot_marker(self.LATE), "#وقفة_مع_آية_18")

    def test_a_bad_input_falls_back_instead_of_crashing(self):
        for bad in ("xyz", "99", "-1", ""):
            self.assertEqual(auto.slot_mode(self.LATE, slot_hour=bad),
                             ("verse", None), bad)


class MarkerGuardTests(unittest.TestCase):
    POSTS = [
        {"id": "1", "created_time": "2026-12-28T06:00:00+0000",
         "message": "أذكار الصباح\n\n#أذكار",
         "attachments": {"data": [{"subattachments": {"data": [{}, {}, {}, {}]}}]}},
        {"id": "2", "created_time": "2026-12-28T12:00:00+0000",
         "message": "وقفة مع آية\n\n#وقفة_مع_آية",
         "attachments": {"data": [{"subattachments": {"data": [{}, {}, {}, {}]}}]}},
    ]

    def test_each_kind_finds_only_its_own_post(self):
        today = datetime(2026, 12, 28).date()
        a = publish_dupe.find_today_carousel(self.POSTS, today=today, marker="#أذكار")
        v = publish_dupe.find_today_carousel(self.POSTS, today=today,
                                             marker="#وقفة_مع_آية")
        self.assertEqual((a or {}).get("id"), "1")
        self.assertEqual((v or {}).get("id"), "2")

    def test_a_kind_without_a_post_is_not_blocked(self):
        today = datetime(2026, 12, 28).date()
        self.assertIsNone(publish_dupe.find_today_carousel(
            self.POSTS[1:], today=today, marker="#أذكار"))


class SlotMarkerTests(unittest.TestCase):
    """كل سلوت بياخد ماركر بالساعة عشان الحارس ميمنعش سلوت بساعة تانية."""

    def test_adhkar_slots_have_distinct_hour_markers(self):
        marks = [auto.slot_marker(datetime(2026, 12, 28, h, 30))
                 for h in (5, 17, 22)]
        self.assertEqual(marks, ["#أذكار_05", "#أذكار_17", "#أذكار_22"])
        self.assertEqual(len(set(marks)), 3)

    def test_verse_slot_marker_carries_its_hour(self):
        self.assertEqual(auto.slot_marker(datetime(2026, 12, 28, 15, 0)),
                         "#وقفة_مع_آية_15")

    def test_marker_for_unknown_hour_is_verse_with_that_hour(self):
        self.assertEqual(auto.slot_marker(datetime(2026, 12, 28, 9, 0)),
                         "#وقفة_مع_آية_09")


if __name__ == "__main__":
    unittest.main()
