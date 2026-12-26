#!/usr/bin/env python3
"""media/brand.py: اسم القناة والتوقيع على الصورة."""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.media import brand

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


class BrandTests(unittest.TestCase):
    def test_default_name(self):
        self.assertEqual(brand.brand_name({}), brand.DEFAULT_NAME)
        self.assertEqual(brand.brand_name({"brand_name": "قناتي"}), "قناتي")

    def test_the_footer_is_the_channel_name_he_asked_for(self):
        self.assertEqual(brand.DEFAULT_NAME, "حكايات النور")

    @unittest.skipUnless(os.path.exists(FONT), "no local font")
    def test_stamp_writes_in_place(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "img.jpg")
            Image.new("RGB", (400, 600), (10, 20, 30)).save(p)
            before = os.path.getsize(p)
            out = brand.stamp(p, name="قناتي", font_path=FONT)
            self.assertEqual(out, p)
            self.assertTrue(os.path.exists(p))
            self.assertNotEqual(os.path.getsize(p), before)


    def test_new_name_and_old_name_blocked(self):
        self.assertEqual(brand.DEFAULT_NAME, "حكايات النور")
        self.assertEqual(brand.brand_name({"brand_name": "تعلم واكتشف"}),
                         "حكايات النور")
        with self.assertRaises(ValueError):
            brand.assert_no_old_name("قناة تعلم واكتشف")
        self.assertTrue(brand.assert_no_old_name("حكايات النور"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
