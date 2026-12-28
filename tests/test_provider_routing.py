"""Provider routing tests: Horde is opt-in and can preserve Cloudflare quota."""
from unittest import TestCase
from unittest.mock import patch

from autovideo.media import providers, ai_horde


class ProviderRoutingTests(TestCase):
    def test_default_keeps_cloudflare_first_and_horde_disabled(self):
        with patch.object(providers.cf_image, "generate", return_value=True) as cf, \
             patch.object(providers.ai_horde, "generate", return_value=True) as horde:
            generate = providers.cf_generate({"ai_horde_enabled": False}, 720, 1280)
            self.assertTrue(generate("prompt", "/tmp/out.jpg"))
            cf.assert_called_once()
            horde.assert_not_called()

    def test_cloudflare_failure_falls_back_to_horde_when_enabled(self):
        with patch.object(providers.cf_image, "generate", return_value=False) as cf, \
             patch.object(providers.ai_horde, "generate", return_value=True) as horde:
            generate = providers.cf_generate({"ai_horde_enabled": True}, 720, 1280)
            self.assertTrue(generate("prompt", "/tmp/out.jpg"))
            cf.assert_called_once()
            horde.assert_called_once()

    def test_horde_first_preserves_cloudflare_quota(self):
        with patch.object(providers.ai_horde, "generate", return_value=True) as horde, \
             patch.object(providers.cf_image, "generate", return_value=True) as cf:
            generate = providers.cf_generate(
                {"ai_horde_enabled": True, "image_provider_order": "horde_first"},
                720, 1280)
            self.assertTrue(generate("prompt", "/tmp/out.jpg"))
            horde.assert_called_once()
            cf.assert_not_called()

    def test_horde_first_falls_back_to_cloudflare_if_horde_fails(self):
        with patch.object(providers.ai_horde, "generate", return_value=False), \
             patch.object(providers.cf_image, "generate", return_value=True) as cf:
            generate = providers.cf_generate(
                {"ai_horde_enabled": True, "image_provider_order": "horde_first"},
                720, 1280)
            self.assertTrue(generate("prompt", "/tmp/out.jpg"))
            cf.assert_called_once()

    def test_build_exposes_media_ledger_callback(self):
        callback = lambda asset: None
        result = providers.build(
            cfg={"gemini_model": "test"}, work="/tmp",
            scenes=[], asset_callback=callback,
            use_stock=False, use_commons=False)
        self.assertIs(result.get("asset_callback"), callback)

    def test_ambiguous_horde_submission_is_not_repeated_across_image_retries(self):
        with patch.object(providers.ai_horde, "generate",
                          side_effect=ai_horde.AIHordeUncertain("unknown")) as horde, \
             patch.object(providers.cf_image, "generate", return_value=True) as cf:
            generate = providers.cf_generate(
                {"ai_horde_enabled": True, "image_provider_order": "horde_first"},
                720, 1280)
            self.assertTrue(generate("prompt", "/tmp/first.jpg"))
            self.assertTrue(generate("prompt", "/tmp/second.jpg"))
            horde.assert_called_once()
            self.assertEqual(cf.call_count, 2)
