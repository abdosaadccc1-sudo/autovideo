import unittest
from unittest.mock import Mock, patch

from autovideo.script import glm_smoke


class GLMSmokeTests(unittest.TestCase):
    def test_rejects_missing_api_key_without_network_call(self):
        with self.assertRaisesRegex(ValueError, "ZAI_API_KEY"):
            glm_smoke.request_payload("")

    def test_accepts_arabic_response(self):
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "تنظيم الوقت يساعد الإنسان على إنجاز مهامه بهدوء وتركيز وتحقيق أهدافه اليومية."}}]}
        with patch("autovideo.script.glm_smoke.requests.post", return_value=response) as post:
            result = glm_smoke.request_payload("dummy-test-key")
        self.assertIn("تنظيم الوقت", result)
        self.assertEqual(post.call_args.kwargs["json"]["model"], "glm-4.7-flash")
        self.assertNotIn("dummy-test-key", str(post.call_args.kwargs["json"]))

    def test_rejects_empty_response(self):
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": ""}}]}
        with patch("autovideo.script.glm_smoke.requests.post", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "empty"):
                glm_smoke.request_payload("dummy-test-key")

    def test_rejects_http_error_without_echoing_response_body(self):
        response = Mock(status_code=401)
        with patch("autovideo.script.glm_smoke.requests.post", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                glm_smoke.request_payload("dummy-test-key")


if __name__ == "__main__":
    unittest.main()