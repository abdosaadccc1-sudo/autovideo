#!/usr/bin/env python3
"""media/thumbnails.py: العنوان والشرائط والتصميم، بصورة حقيقية عبر PIL."""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.media import thumb_pro
from autovideo.media import thumbnails as T

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


class SplitTests(unittest.TestCase):
    def test_long_text_splits_into_two_parts(self):
        a, b = T.thumb_split({"thumb_text": "اختراع غيّر صوت العالم كله"})
        self.assertEqual(a + " " + b, "اختراع غيّر صوت العالم كله")
        self.assertTrue(b)

    def test_short_text_falls_back(self):
        a, b = T.thumb_split({"thumb_text": "لغز"})
        self.assertEqual(a, "لغز")
        self.assertEqual(b, "شاهد الآن")

    def test_title_prefers_a_long_thumb_text(self):
        self.assertEqual(T.thumb_title({"thumb_text": "عنوان غلاف طويل جدا",
                                        "title": "العنوان الحقيقي"}),
                         "عنوان غلاف طويل جدا")
        self.assertEqual(T.thumb_title({"thumb_text": "قصير",
                                        "title": "العنوان الحقيقي هنا"}), "العنوان الحقيقي هنا")

    def test_outfit_table(self):
        self.assertIn("astronaut", T.outfit_for("رحلة إلى المريخ"))
        self.assertIn("lab coat", T.outfit_for("تجربة كيمياء"))
        self.assertEqual(T.outfit_for("كلام عادي"), T.DEFAULT_OUTFIT)


@unittest.skipUnless(os.path.exists(FONT), "no local font to draw with")
class RenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        from PIL import Image
        for i in (0, 1):
            Image.new("RGB", (640, 360), (30 + i * 20, 40, 90)).save(
                os.path.join(self.work, "%d.jpg" % i))
        self._orig_font = thumb_pro._find_font_path
        thumb_pro._find_font_path = lambda: FONT

    def tearDown(self):
        thumb_pro._find_font_path = self._orig_font
        self.tmp.cleanup()

    def test_youtube_thumbnail_is_1280x720(self):
        from PIL import Image
        job = {"thumb_text": "اختراع غيّر صوت العالم", "title": "عنوان"}
        out = T.make_thumb(job, "youtube", work=self.work)
        with Image.open(out) as im:
            self.assertEqual(im.size, (1280, 720))

    def test_facebook_thumbnail_is_1200x630(self):
        from PIL import Image
        job = {"thumb_text": "لغز البحر", "title": "عنوان"}
        out = T.make_thumb_fb(job, work=self.work)
        with Image.open(out) as im:
            self.assertEqual(im.size, (1200, 630))

    def test_art_step_falls_back_to_panel(self):
        from PIL import Image
        job = {"thumb_text": "عنوان الغلاف هنا", "title": "عنوان"}
        def broken(job):
            raise RuntimeError("no art")
        out = T.make_thumb(job, "youtube", work=self.work, art_fn=broken)
        with Image.open(out) as im:
            self.assertEqual(im.size, (1280, 720))


if __name__ == "__main__":
    unittest.main(verbosity=2)
