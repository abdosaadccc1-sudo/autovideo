#!/usr/bin/env python3
"""logs.secrets: أي سر في الإعدادات بيتحجب، بأي شكل (نص/قايمة/قاموس جوه قاموس)."""
import unittest

import helpers  # noqa: F401

from autovideo import logs


class SecretsTests(unittest.TestCase):
    def test_flat_string_keys_are_found(self):
        cfg = {"gemini_key": "AIzaSyFAKEKEY1234567890", "privacy": "unlisted"}
        self.assertEqual(logs.secrets(cfg), ["AIzaSyFAKEKEY1234567890"])

    def test_cf_pool_tokens_are_found(self):
        # الشكل ده هو اللي كان بيفوّت التوكنات: قايمة dicts
        cfg = {"cf_pool": [{"token": "cf-token-aaaaaaaaaaaa", "account": "acc-1"},
                           {"token": "cf-token-bbbbbbbbbbbb", "account": "acc-2"}]}
        got = logs.secrets(cfg)
        self.assertIn("cf-token-aaaaaaaaaaaa", got)
        self.assertIn("cf-token-bbbbbbbbbbbb", got)

    def test_nested_lists_of_dicts_are_walked(self):
        cfg = {"providers": {"images": [{"name": "cf", "token": "tok-nested-1234567890"},
                                        {"name": "poll"}],
                             "keys": [["inner-secret-value-1"]]}}
        got = logs.secrets(cfg)
        self.assertIn("tok-nested-1234567890", got)
        self.assertIn("inner-secret-value-1", got)

    def test_bare_tokens_are_caught_even_without_a_secret_key_name(self):
        cfg = {"cf_token": "0123456789abcdef0123456789abcdef"}
        self.assertIn("0123456789abcdef0123456789abcdef", logs.secrets(cfg))

    def test_plain_text_values_are_not_redacted(self):
        cfg = {"outro_text": "اشترك في القناة وفعل الجرس عشان يوصلك كل جديد",
               "privacy": "unlisted", "brand": "تعلم واكتشف"}
        self.assertEqual(logs.secrets(cfg), [])

    def test_short_values_are_ignored(self):
        cfg = {"gemini_key": "short", "cf_token": "tiny"}
        self.assertEqual(logs.secrets(cfg), [])

    def test_redact_removes_the_token_from_an_error_message(self):
        cfg = {"cf_pool": [{"token": "cf-token-aaaaaaaaaaaa", "account": "acc-1"}]}
        msg = "CF rejected request 401 for cf-token-aaaaaaaaaaaa"
        self.assertNotIn("cf-token-aaaaaaaaaaaa", logs.redact(msg, cfg))
        self.assertIn("***", logs.redact(msg, cfg))

    def test_longest_secret_is_replaced_first(self):
        cfg = {"cf_pool": [{"token": "abcdefgh12345678"},
                           {"token": "abcdefgh12345678EXTRA"}]}
        out = logs.redact("x abcdefgh12345678EXTRA y", cfg)
        self.assertNotIn("EXTRA", out)


class ModelNameTests(unittest.TestCase):
    """اسم موديل أو صوت طويل بيبان زي توكن، بس إخفاؤه بيضيّع اللوج."""

    def test_a_long_model_name_is_not_masked(self):
        cfg = {"gemini_key": "AIzaSyFAKEKEY1234567890",
               "gemini_model": "gemini-2.5-flash-preview-09-2025",
               "gemini_fallbacks": ["gemini-3-pro-preview-2025"]}
        self.assertNotIn("gemini-2.5-flash-preview-09-2025", logs.secrets(cfg))
        self.assertNotIn("gemini-3-pro-preview-2025", logs.secrets(cfg))
        msg = ("Gemini model m1 out of quota (HTTP 429), "
               "rotating to gemini-3-pro-preview-2025")
        self.assertIn("rotating to gemini-3-pro-preview-2025", logs.redact(msg, cfg))

    def test_a_voice_name_is_not_masked(self):
        cfg = {"azure_voice": "en-US-AvaMultilingualNeural", "voice_rate": "-8%"}
        line = "PACE: 87 wpm from 1 sample (en-US-AvaMultilingualNeural, -8%)"
        self.assertIn("en-US-AvaMultilingualNeural", logs.redact(line, cfg))

    def test_a_real_key_is_still_masked(self):
        cfg = {"azure_speech_key": "0123456789abcdef0123456789abcdef"}
        out = logs.redact("key 0123456789abcdef0123456789abcdef rejected", cfg)
        self.assertNotIn("0123456789abcdef0123456789abcdef", out)

    def test_a_bare_key_without_a_secret_key_name_is_still_masked(self):
        cfg = {"cf": "AIzaSyFAKEKEY1234567890"}
        self.assertIn("AIzaSyFAKEKEY1234567890", logs.secrets(cfg))

    def test_a_key_under_a_model_key_name_is_still_masked(self):
        cfg = {"gemini_model_key": "0123456789abcdef0123456789abcdef"}
        self.assertIn("0123456789abcdef0123456789abcdef", logs.secrets(cfg))


if __name__ == "__main__":
    unittest.main()
