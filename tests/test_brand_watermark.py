"""الاسم على الفيديو: «حكايات النور» بس، مش الاسم القديم.

الاسم القديم كان متثبت حرفيًا في مسار العلامة المائية (video.py) وفي احتياطي
المقاطع (clips/render.py)، فالفيديو كان بيطلع بالاسم القديم حتى بعد تغييره
في brand.py.
"""
import inspect
import unittest
from unittest import mock

from autovideo.clips import render
from autovideo.media import brand, video

OLD = "تعلم واكتشف"


class WatermarkNameTests(unittest.TestCase):
    def test_the_watermark_uses_the_brand_name(self):
        with mock.patch.object(video.glob, "glob", return_value=["/tmp/font.ttf"]):
            vf = video._watermark_filter()
        self.assertIn(brand.DEFAULT_NAME, vf)
        self.assertNotIn(OLD, vf)

    def test_the_old_name_is_gone_from_the_video_paths(self):
        for mod in (video, render):
            self.assertNotIn(OLD, inspect.getsource(mod),
                             "%s لسه بيطلع الاسم القديم" % mod.__name__)

    def test_the_watermark_name_survives_a_filter_breaking_name(self):
        with mock.patch("autovideo.media.brand.brand_name",
                        return_value="حكايات: النور"):
            self.assertEqual(video._watermark_name(), "حكايات  النور")


if __name__ == "__main__":
    unittest.main()

