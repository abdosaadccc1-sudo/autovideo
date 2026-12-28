import unittest
from unittest.mock import patch

from autovideo import notify


class NtfyNoticeTests(unittest.TestCase):
    def test_sends_utf8_message_without_logging_topic(self):
        captured = {}

        class Response:
            def close(self):
                captured["closed"] = True

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["data"] = request.data
            captured["headers"] = dict(request.header_items())
            captured["timeout"] = timeout
            return Response()

        with patch("autovideo.notify.config.get", side_effect=lambda key, default=None: {
            "ntfy_topic": "private-topic_123",
            "ntfy_server": "https://ntfy.sh",
        }.get(key, default)):
            self.assertTrue(notify.ntfy_notice("فشل الرفع", "حدث خطأ", "error", opener))

        self.assertEqual(captured["url"], "https://ntfy.sh/private-topic_123")
        self.assertEqual(captured["data"], "حدث خطأ".encode("utf-8"))
        self.assertEqual(captured["timeout"], 8)
        self.assertEqual(captured["headers"]["Priority"], "4")
        self.assertTrue(captured["closed"])

    def test_missing_topic_is_a_safe_noop(self):
        with patch("autovideo.notify.config.get", return_value=None):
            self.assertFalse(notify.ntfy_notice("title", "body", opener=lambda *_a, **_k: self.fail()))

    def test_rejects_unsafe_topic_and_non_https_server(self):
        with patch("autovideo.notify.config.get", side_effect=lambda key, default=None: {
            "ntfy_topic": "../private",
            "ntfy_server": "https://ntfy.sh",
        }.get(key, default)):
            self.assertFalse(notify.ntfy_notice("title", "body", opener=lambda *_a, **_k: self.fail()))
        with patch("autovideo.notify.config.get", side_effect=lambda key, default=None: {
            "ntfy_topic": "private-topic",
            "ntfy_server": "http://ntfy.sh",
        }.get(key, default)):
            self.assertFalse(notify.ntfy_notice("title", "body", opener=lambda *_a, **_k: self.fail()))


if __name__ == "__main__":
    unittest.main()
