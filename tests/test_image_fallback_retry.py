#!/usr/bin/env python3
"""إعادة محاولة المزود البديل: فشل أول مرة مش نهاية المشهد."""
import io
import os
import shutil
import tempfile
import unittest

import helpers  # noqa: F401

from PIL import Image

from autovideo.media import images


class Resp:
    def __init__(self, status=200, content=b""):
        self.status_code = status
        self.ok = 200 <= status < 300
        self.content = content


class FakeRequests:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def get(self, url, timeout=None):
        self.urls.append(url)
        if not self.responses:
            return Resp(500)
        return self.responses.pop(0)


def jpeg_bytes(w=1024, h=576):
    im = Image.new("RGB", (w, h), (90, 110, 130))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._orig = (images.requests, images.time.sleep)
        self.sleeps = []
        images.time.sleep = self.sleeps.append
        self.scene = {"narration": "نص", "image_prompt": "a temple"}
        self.cfg = {"image_fallback": "crop", "video_res": "1280x720"}

    def tearDown(self):
        images.requests, images.time.sleep = self._orig
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_first_failure_then_success_yields_an_image(self):
        fake = FakeRequests([Resp(429), Resp(200, jpeg_bytes())])
        images.requests = fake
        path = images.ai_image(0, self.scene, work=self.dir, cfg=self.cfg)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(len(fake.urls), 2)
        self.assertNotEqual(fake.urls[0], fake.urls[1], "كل محاولة لازم بذرة جديدة")
        self.assertEqual(self.scene.get("fallback_image"), "crop")

    def test_retry_count_is_configurable(self):
        fake = FakeRequests([Resp(503)] * 5)
        images.requests = fake
        cfg = dict(self.cfg, image_fallback_retries=1)
        with self.assertRaises(RuntimeError):
            images.ai_image(0, self.scene, work=self.dir, cfg=cfg)
        self.assertEqual(len(fake.urls), 2)

    def test_exhausting_retries_still_raises(self):
        fake = FakeRequests([Resp(429)] * 10)
        images.requests = fake
        with self.assertRaises(RuntimeError):
            images.ai_image(0, self.scene, work=self.dir, cfg=self.cfg)
        self.assertEqual(len(fake.urls), 3)      # محاولة + 2 إعادة

    def test_http_error_also_retries(self):
        fake = FakeRequests([Resp(500), Resp(200, jpeg_bytes())])
        images.requests = fake
        self.assertTrue(os.path.exists(
            images.ai_image(0, self.scene, work=self.dir, cfg=self.cfg)))
        self.assertEqual(len(fake.urls), 2)

    def test_backoff_is_short_and_configurable(self):
        fake = FakeRequests([Resp(429), Resp(200, jpeg_bytes())])
        images.requests = fake
        images.ai_image(0, self.scene, work=self.dir,
                        cfg=dict(self.cfg, image_retry_sleep=1))
        self.assertEqual(self.sleeps, [1.0])


if __name__ == "__main__":
    unittest.main()
