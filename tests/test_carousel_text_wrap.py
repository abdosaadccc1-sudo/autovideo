"""تقسيم نص الذكر على الشرائح: مفيش شريحة فتافيت ومفيش كلمة تضيع."""
import unittest

from autovideo.carousel import explain

# الذكر اللي طلع منه شريحة فيها «الْعَلِيمُ)) (ثلاث مرَّات).» لوحدها.
LONG_DHIKR = ("((بِسْمِ اللَّهِ الَّذِي لاَ يَضُرُّ مَعَ اسْمِهِ شَيْءٌ فِي "
              "الْأَرْضِ وَلاَ فِي السَّمَاءِ وَهُوَ السَّمِيعُ الْعَلِيمُ)) "
              "(ثلاث مرَّات).")


class WrapBalancedTests(unittest.TestCase):
    def test_a_short_text_stays_on_one_slide(self):
        self.assertEqual(explain.wrap_balanced("((سبحان الله وبحمده))"), ["((سبحان الله وبحمده))"])

    def test_a_long_text_is_split_evenly_not_greedily(self):
        parts = explain.wrap_balanced(LONG_DHIKR, max_chars=110)
        self.assertGreater(len(parts), 1)
        for p in parts:
            self.assertGreaterEqual(len(p), 40, p)

    def test_no_word_is_lost(self):
        parts = explain.wrap_balanced(LONG_DHIKR, max_chars=110)
        self.assertEqual(" ".join(parts).split(), LONG_DHIKR.split())

    def test_the_last_slide_is_not_a_fragment(self):
        parts = explain.wrap_balanced(LONG_DHIKR, max_chars=110)
        self.assertGreaterEqual(len(parts[-1]), 40, parts)

    def test_empty_text_gives_no_slides(self):
        self.assertEqual(explain.wrap_balanced(""), [])
