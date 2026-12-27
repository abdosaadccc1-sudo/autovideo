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


if __name__ == "__main__":
    unittest.main()
