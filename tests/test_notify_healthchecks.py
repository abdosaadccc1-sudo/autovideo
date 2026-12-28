import unittest
from unittest.mock import patch

from autovideo import notify


class HealthchecksFailureTests(unittest.TestCase):
    def test_missing_url_is_safe_noop(self):
        with patch("autovideo.notify.config.get", return_value=None):
            self.assertFalse(notify.healthchecks_failure(opener=lambda *_a, **_k: self.fail()))

    def test_sends_fail_ping_and_closes_response(self):
        seen = {}
        class Response:
            def close(self):
                seen["closed"] = True
        def opener(url, timeout):
            seen["url"] = url
            seen["timeout"] = timeout
            return Response()
        with patch("autovideo.notify.config.get", side_effect=lambda key, default=None: {
            "healthchecks_failure_url": "https://hc-ping.com/private-uuid",
        }.get(key, default)):
            self.assertTrue(notify.healthchecks_failure(opener))
        self.assertEqual(seen["url"], "https://hc-ping.com/private-uuid/fail")
        self.assertEqual(seen["timeout"], 8)
        self.assertTrue(seen["closed"])

    def test_rejects_non_healthchecks_or_non_https_url(self):
        with patch("autovideo.notify.config.get", side_effect=lambda key, default=None: {
            "healthchecks_failure_url": "http://example.com/secret",
        }.get(key, default)):
            self.assertFalse(notify.healthchecks_failure(opener=lambda *_a, **_k: self.fail()))


if __name__ == "__main__":
    unittest.main()