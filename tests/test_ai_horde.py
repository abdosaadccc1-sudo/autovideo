#!/usr/bin/env python3
"""Mocked contract tests for the opt-in AI Horde adapter."""
import base64, os, tempfile, unittest
from unittest import mock
from PIL import Image
from autovideo.media import ai_horde

class Response:
    def __init__(self, status=200, data=None): self.status_code, self._data = status, data or {}
    def json(self): return self._data

class AIHordeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "out.jpg")
        self.cfg = {"ai_horde_enabled": True, "ai_horde_api_key": "test-registered-key"}
        src = os.path.join(self.tmp.name, "source.png")
        Image.new("RGB", (64, 64), (120, 80, 40)).save(src)
        with open(src, "rb") as f: self.image_b64 = base64.b64encode(f.read()).decode("ascii")

    def test_disabled_means_no_network(self):
        with mock.patch.object(ai_horde.requests, "post") as post:
            self.assertFalse(ai_horde.generate("test", self.path, 512, 512, {})); post.assert_not_called()

    def test_missing_registered_key_means_no_network(self):
        with mock.patch.object(ai_horde.requests, "post") as post:
            self.assertFalse(ai_horde.generate("test", self.path, 512, 512,
                                               {"ai_horde_enabled": True},
                                               log=lambda *_: None))
            post.assert_not_called()

    def test_success_submits_once_polls_and_saves_valid_image(self):
        with mock.patch.object(ai_horde.requests, "post", return_value=Response(202, {"id": "job-1"})) as post, mock.patch.object(ai_horde.requests, "get", side_effect=[Response(200, {"done": True}), Response(200, {"generations": [{"img": self.image_b64}]})]), mock.patch.object(ai_horde.time, "sleep"):
            self.assertTrue(ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None))
            self.assertEqual(post.call_count, 1)
            self.assertFalse(post.call_args.kwargs["json"]["shared"])
            self.assertNotEqual(post.call_args.kwargs["headers"]["apikey"], "0000000000")
            with Image.open(self.path) as image: self.assertEqual(image.size, (512, 512))

    def test_submit_failure_does_not_retry(self):
        with mock.patch.object(ai_horde.requests, "post", return_value=Response(429)) as post:
            self.assertFalse(ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)); self.assertEqual(post.call_count, 1)

    def test_submit_server_error_is_uncertain(self):
        for status in (408, 425, 500, 502, 503):
            with self.subTest(status=status), mock.patch.object(ai_horde.requests, "post", return_value=Response(status)) as post:
                with self.assertRaises(ai_horde.AIHordeUncertain):
                    ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)
                self.assertEqual(post.call_count, 1)

    def test_submit_payload_does_not_pin_a_nonexistent_model_alias(self):
        with mock.patch.object(ai_horde.requests, "post", return_value=Response(429)) as post:
            ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)
            self.assertNotIn("models", post.call_args.kwargs["json"])

    def test_faulted_job_does_not_resubmit(self):
        with mock.patch.object(ai_horde.requests, "post", return_value=Response(202, {"id": "job-2"})) as post, mock.patch.object(ai_horde.requests, "get", return_value=Response(200, {"faulted": True})), mock.patch.object(ai_horde.time, "sleep"):
            self.assertFalse(ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)); self.assertEqual(post.call_count, 1)

    def test_timeout_after_acceptance_is_explicitly_uncertain(self):
        with mock.patch.object(ai_horde.requests, "post", return_value=Response(202, {"id": "job-timeout"})) as post, mock.patch.object(ai_horde.requests, "get") as get, mock.patch.object(ai_horde, "MAX_WAIT", 0):
            with self.assertRaises(ai_horde.AIHordeUncertain):
                ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)
            self.assertEqual(post.call_count, 1)
            get.assert_not_called()

    def test_submit_transport_timeout_is_uncertain(self):
        with mock.patch.object(ai_horde.requests, "post", side_effect=ai_horde.requests.Timeout("lost")) as post:
            with self.assertRaises(ai_horde.AIHordeUncertain):
                ai_horde.generate("test", self.path, 512, 512, self.cfg, log=lambda *_: None)
            self.assertEqual(post.call_count, 1)

    def test_rejects_remote_url_instead_of_fetching_it(self):
        self.assertIsNone(ai_horde._decode_image("https://example.com/image.png"))

    def test_bad_dimensions_fail_before_network(self):
        with mock.patch.object(ai_horde.requests, "post") as post:
            self.assertFalse(ai_horde.generate("test", self.path, 64, 64, self.cfg, log=lambda *_: None)); post.assert_not_called()

if __name__ == "__main__": unittest.main()
