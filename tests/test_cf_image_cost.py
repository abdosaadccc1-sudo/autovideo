#!/usr/bin/env python3
"""تكلفة صورة Cloudflare: موديل رخيص، مقاس صغير، دوران التوكنات، وتكلفة في اللوج.

الحالة اللي بيمنعها: أربع صور بـflux-2-klein (≈2,100 neuron للصورة) والحصة
اليومية (10,000) تخلص قبل ما الفيديو يخلص.
"""
import os
import tempfile
import unittest
from io import BytesIO
from unittest import mock

import helpers  # noqa: F401

from PIL import Image

from autovideo.media import cf_image


def _jpeg(size=512):
    buf = BytesIO()
    Image.new("RGB", (size, size), (120, 90, 60)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class _Resp:
    def __init__(self, code, content=b"", ctype="application/json", text=""):
        self.status_code = code
        self.ok = 200 <= code < 300
        self.headers = {"content-type": ctype}
        self.content = content
        self.text = text

    def json(self):
        return {}


class CostTests(unittest.TestCase):
    def setUp(self):
        cf_image.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.logs = []

    def tearDown(self):
        cf_image.reset()
        self.tmp.cleanup()

    def _run(self, responses, cfg, vw=1280, vh=720):
        calls = []

        def fake_post(url, headers=None, files=None, timeout=None, json=None):
            token = str((headers or {}).get("Authorization", "")).replace("Bearer ", "")
            calls.append({"token": token, "url": url, "files": files, "json": json})
            return responses(token)

        path = os.path.join(self.work, "0.jpg")
        with mock.patch.object(cf_image, "MIN_GAP", 0), \
             mock.patch.object(cf_image.requests, "post", fake_post):
            ok = cf_image.generate("a cave entrance in a rocky mountain", path,
                                   vw, vh, cfg, None, log=self.logs.append)
        return ok, path, calls

    def test_the_default_model_is_the_cheap_one(self):
        self.assertEqual(cf_image.model_for({}), "@cf/black-forest-labs/flux-1-schnell")

    def test_the_configured_model_is_used(self):
        cfg = {"cf_token": "t1", "cf_account": "a1", "cf_image_model": "@cf/other/model"}
        ok, path, calls = self._run(lambda t: _Resp(200, _jpeg(), "image/jpeg"), cfg)
        self.assertTrue(ok, self.logs)
        self.assertIn("@cf/other/model", calls[0]["url"])

    def test_generation_is_small_with_few_steps(self):
        cfg = {"cf_token": "t1", "cf_account": "a1"}
        ok, path, calls = self._run(lambda t: _Resp(200, _jpeg(), "image/jpeg"), cfg)
        self.assertTrue(ok, self.logs)
        # الموديل بياخد JSON: prompt وsteps بس، والمقاس بيتعمل بعد كده بالتكبير
        body = calls[0]["json"]
        self.assertIsNone(calls[0]["files"], "multipart مش المفروض يتبعت من غير صورة مرجعية")
        self.assertEqual(body["steps"], 4)
        self.assertNotIn("width", body)
        self.assertNotIn("height", body)

    def test_the_upscale_produces_the_video_frame_size(self):
        cfg = {"cf_token": "t1", "cf_account": "a1"}
        ok, path, _ = self._run(lambda t: _Resp(200, _jpeg(), "image/jpeg"), cfg)
        self.assertTrue(ok, self.logs)
        with Image.open(path) as im:
            self.assertEqual(im.size, (1280, 720))

    def test_a_429_moves_to_the_next_token_and_stays_there(self):
        cfg = {"cf_pool": [{"token": "t1", "account": "a1"},
                           {"token": "t2", "account": "a2"}]}

        def responses(token):
            if token == "t1":
                return _Resp(429, b"", text='{"errors":[{"code":10000}]}')
            return _Resp(200, _jpeg(), "image/jpeg")

        ok, path, calls = self._run(responses, cfg)
        self.assertTrue(ok, self.logs)
        self.assertEqual([c["token"] for c in calls], ["t1", "t2"])
        # الصورة اللي بعدها بتروح للتوكن الحي على طول، من غير ما تلمس الميت
        ok2, _, calls2 = self._run(responses, cfg)
        self.assertTrue(ok2, self.logs)
        self.assertTrue(calls2)
        self.assertTrue(all(c["token"] == "t2" for c in calls2), calls2)

    def test_the_estimated_cost_is_logged_per_image_and_per_run(self):
        cfg = {"cf_token": "t1", "cf_account": "a1"}
        self._run(lambda t: _Resp(200, _jpeg(), "image/jpeg"), cfg)
        text = "\n".join(self.logs)
        self.assertIn("neurons this image", text)
        self.assertIn("neurons this run", text)
        self.assertIn(str(cf_image.estimate_neurons(
            cf_image.MODEL, 512, 512, 4)), text)
        self.assertEqual(cf_image.stats()["images"], 1)

    def test_the_cost_table_makes_the_cheap_model_about_43_neurons(self):
        cheap = cf_image.estimate_neurons("@cf/black-forest-labs/flux-1-schnell",
                                          512, 512, 4)
        expensive = cf_image.estimate_neurons("@cf/black-forest-labs/flux-2-klein-4b",
                                              1024, 1024, 4)
        self.assertLess(cheap, 50)
        self.assertGreater(expensive, 2000)


class ExhaustedTests(unittest.TestCase):
    def setUp(self):
        cf_image.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        cf_image.reset()
        self.tmp.cleanup()

    def test_pollinations_still_runs_when_every_token_is_exhausted(self):
        from autovideo.media import images as I
        cfg = {"cf_token": "t1", "cf_account": "a1", "image_fallback": "crop"}

        with mock.patch.object(cf_image, "MIN_GAP", 0), \
             mock.patch.object(cf_image.requests, "post",
                               lambda *a, **k: _Resp(429, b"", text="429")):
            self.assertFalse(cf_image.generate("x", os.path.join(self.work, "cf.jpg"),
                                               1280, 720, cfg, None,
                                               log=lambda *a: None))
        self.assertTrue(cf_image.off(), "التوكن اتشال للتشغيل كله")

        def fake_get(url, timeout=None, **kw):
            return _Resp(200, _jpeg(720), "image/jpeg")

        with mock.patch.object(I.requests, "get", fake_get):
            path = I.ai_image(0, {"image_prompt": "a cave entrance in a rocky mountain"},
                              self.work, cfg, "STYLE",
                              lambda prompt, p: cf_image.generate(
                                  prompt, p, 1280, 720, cfg, None, log=lambda *a: None))
        self.assertTrue(os.path.exists(path))
        with Image.open(path) as im:
            self.assertEqual(im.size, (1280, 720))


if __name__ == "__main__":
    unittest.main()
