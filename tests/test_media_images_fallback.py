#!/usr/bin/env python3
"""image_fallback: الصورة البديلة لما Cloudflare يفشل.

صور Pollinations فيها لوجو في نفس ركن العلامة المائية بتاعتنا، فالأوضاع تلاتة:
none (المشهد يفشل)، pollinations (زي ما هي، للاختبار)، crop (نقص شريط اللوجو).
"""
import io
import os
import tempfile
import unittest

import helpers  # noqa: F401

from PIL import Image, ImageDraw

from autovideo.media import images


class FakeResp:
    ok = True
    status_code = 200

    def __init__(self, content):
        self.content = content


class FakeRequests:
    def __init__(self, content):
        self.content = content
        self.calls = 0

    def get(self, url, timeout=None):
        self.calls += 1
        return FakeResp(self.content)


def _jpeg_with_logo(w=1024, h=576):
    """صورة عليها مربع أبيض في الركن اليمين تحت زي لوجو Pollinations."""
    im = Image.new("RGB", (w, h), (40, 60, 90))
    d = ImageDraw.Draw(im)
    d.rectangle([w - 140, h - 40, w - 10, h - 8], fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _bright_bottom_right(path, share_w=0.15, share_h=0.10):
    with Image.open(path) as im:
        im = im.convert("L")
        w, h = im.size
        box = (int(w * (1 - share_w)), int(h * (1 - share_h)), w, h)
        px = list(im.crop(box).getdata())
    return sum(1 for p in px if p > 240) / float(len(px))


class ModeTests(unittest.TestCase):
    def test_default_is_none(self):
        self.assertEqual(images.fallback_mode({}), "none")

    def test_unknown_value_falls_back_to_none(self):
        self.assertEqual(images.fallback_mode({"image_fallback": "pollination"}), "none")

    def test_crop_value_is_accepted(self):
        self.assertEqual(images.fallback_mode({"image_fallback": "crop"}), "crop")


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.scene = {"narration": "نص", "image_prompt": "a temple"}
        self.content = _jpeg_with_logo()
        self._orig = images.requests
        self.fake = FakeRequests(self.content)
        images.requests = self.fake

    def tearDown(self):
        images.requests = self._orig
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_none_fails_the_scene_without_any_network_call(self):
        cfg = {"image_fallback": "none", "video_res": "1280x720"}
        with self.assertRaises(RuntimeError):
            images.ai_image(0, self.scene, work=self.dir, cfg=cfg, cf_image_fn=None)
        self.assertEqual(self.fake.calls, 0)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "0.jpg")))

    def test_pollinations_mode_keeps_their_logo_and_is_marked(self):
        cfg = {"image_fallback": "pollinations", "video_res": "1280x720"}
        path = images.ai_image(0, self.scene, work=self.dir, cfg=cfg, cf_image_fn=None)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.scene.get("fallback_image"), "pollinations")
        self.assertGreater(_bright_bottom_right(path), 0.05)

    def test_crop_mode_removes_the_logo_and_fills_the_frame(self):
        cfg = {"image_fallback": "crop", "video_res": "1280x720"}
        path = images.ai_image(0, self.scene, work=self.dir, cfg=cfg, cf_image_fn=None)
        self.assertEqual(self.scene.get("fallback_image"), "crop")
        with Image.open(path) as im:
            self.assertEqual(im.size, (1280, 720))
        self.assertLess(_bright_bottom_right(path), 0.01)


if __name__ == "__main__":
    unittest.main()
