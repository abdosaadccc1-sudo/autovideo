import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from autovideo.media.thumbnails import generate_thumb_bg
from autovideo.pipeline.build import Hooks


class GeneratedThumbnailBackgroundTests(unittest.TestCase):
    def test_cloudflare_background_is_created_for_topic(self):
        with tempfile.TemporaryDirectory() as work:
            cfg = {"cf_ai_token": "test-token", "cf_account": "test-account"}

            def fake_generate(prompt, out, width, height, config, ref, log=print):
                self.assertIn("موضوع الاختبار", prompt)
                self.assertIn("No text", prompt)
                self.assertEqual((width, height), (1280, 720))
                Image.new("RGB", (1280, 720), (30, 90, 140)).save(out, "JPEG")
                return True

            with patch("autovideo.media.cf_image.generate", side_effect=fake_generate):
                path = generate_thumb_bg("موضوع الاختبار", cfg=cfg, work=work,
                                         log=lambda *_: None)
            self.assertEqual(path, os.path.join(work, "thumb_bg.jpg"))
            self.assertTrue(os.path.isfile(path))
            with Image.open(path) as im:
                self.assertEqual(im.size, (1280, 720))

    def test_missing_credentials_use_local_scene_fallback_without_request(self):
        with tempfile.TemporaryDirectory() as work:
            with patch("autovideo.media.cf_image.generate") as generate:
                path = generate_thumb_bg("موضوع", cfg={}, work=work,
                                         log=lambda *_: None)
            self.assertIsNone(path)
            generate.assert_not_called()

    def test_cloudflare_failure_is_nonfatal_and_cleans_partial_file(self):
        with tempfile.TemporaryDirectory() as work:
            cfg = {"cf_ai_token": "test-token", "cf_account": "test-account"}

            def fake_generate(prompt, out, width, height, config, ref, log=print):
                Image.new("RGB", (1280, 720), (10, 20, 30)).save(out, "JPEG")
                return False

            with patch("autovideo.media.cf_image.generate", side_effect=fake_generate):
                path = generate_thumb_bg("موضوع", cfg=cfg, work=work,
                                         log=lambda *_: None)
            self.assertIsNone(path)
            self.assertFalse(os.path.exists(os.path.join(work, "thumb_bg.jpg")))

    def test_pipeline_has_automatic_thumbnail_background_hook(self):
        self.assertTrue(callable(Hooks().thumb_bg))
        custom = lambda topic: "custom:" + topic
        self.assertIs(Hooks(thumb_bg=custom).thumb_bg, custom)


if __name__ == "__main__":
    unittest.main()
