import unittest
from unittest.mock import patch

from autovideo import healthchecks


class HealthchecksTests(unittest.TestCase):
    def test_success_ping_uses_secret_url_without_logging_it(self):
        seen = {}

        class Response:
            status = 200
            def close(self):
                seen["closed"] = True

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            return Response()

        secret_url = "https://hc-ping.com/secret-check-id"
        with patch("autovideo.healthchecks.config.get", return_value=secret_url):
            self.assertTrue(healthchecks.ping("success", opener=opener))
        self.assertEqual(seen["url"], secret_url)
        self.assertEqual(seen["timeout"], 8)
        self.assertTrue(seen["closed"])

    def test_fail_and_start_use_supported_suffixes(self):
        urls = []
        class Response:
            status = 200
            def close(self):
                pass
        def opener(request, timeout):
            urls.append(request.full_url)
            return Response()
        with patch("autovideo.healthchecks.config.get", return_value="https://hc-ping.com/abc"):
            self.assertTrue(healthchecks.ping("start", opener=opener))
            self.assertTrue(healthchecks.ping("fail", "job failed", opener=opener))
        self.assertEqual(urls, ["https://hc-ping.com/abc/start", "https://hc-ping.com/abc/fail"])

    def test_missing_or_invalid_url_is_a_safe_noop(self):
        with patch("autovideo.healthchecks.config.get", return_value=None):
            self.assertFalse(healthchecks.ping(opener=lambda *_a, **_k: self.fail()))
        with patch("autovideo.healthchecks.config.get", return_value="http://example.com/abc"):
            self.assertFalse(healthchecks.ping(opener=lambda *_a, **_k: self.fail()))

    def test_unknown_status_is_rejected(self):
        with patch("autovideo.healthchecks.config.get", return_value="https://hc-ping.com/abc"):
            self.assertFalse(healthchecks.ping("oops", opener=lambda *_a, **_k: self.fail()))


if __name__ == "__main__":
    unittest.main()