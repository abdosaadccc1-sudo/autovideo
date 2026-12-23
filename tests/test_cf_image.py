#!/usr/bin/env python3
"""سلوك توكنات Cloudflare لما بيرد 429: مفيش انتظار، والمزود اللي بعده بياخد.

الخلاصة اللي الكود بيدافع عنها: 429 معناه حصة الحساب خلصت، فالاستنى 900 ثانية
مش هيفيد، ولازم المشهد يروح لمزود تاني في نفس اللحظة.
"""
import time
import unittest

import helpers  # noqa: F401

from autovideo.media import cf_image


class FakeResp:
    def __init__(self, status=429, headers=None, content=b"", payload=None):
        self.status_code = status
        self.ok = 200 <= status < 300
        self.headers = headers or {}
        self.content = content
        self._payload = payload or {}
        self.text = "error"

    def json(self):
        return self._payload


class FakeRequests:
    RequestException = Exception

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, files=None, timeout=None, json=None):
        self.calls.append(url)
        if not self.responses:
            return FakeResp(429)
        return self.responses.pop(0)


CFG = {"cf_pool": [{"token": "t1", "account": "a1"}, {"token": "t2", "account": "a2"}]}


class CooldownTests(unittest.TestCase):
    def setUp(self):
        cf_image.reset()
        self._orig = cf_image.requests

    def tearDown(self):
        cf_image.requests = self._orig
        cf_image.reset()

    def test_429_does_not_sleep_and_hands_over(self):
        fake = FakeRequests([FakeResp(429), FakeResp(429)])
        cf_image.requests = fake
        t0 = time.time()
        ok = cf_image.generate("prompt", "/tmp/nope.jpg", 1280, 720, CFG, log=lambda *a: None)
        dt = time.time() - t0
        self.assertFalse(ok)
        self.assertEqual(len(fake.calls), 2)      # توكن واحد لكل محاولة
        self.assertLess(dt, 3.0)                  # من غير أي انتظار 900 ثانية
        self.assertTrue(cf_image.off())           # CF اتقفل لباقي التشغيل

    def test_after_all_tokens_are_gone_no_more_calls(self):
        cf_image.requests = FakeRequests([FakeResp(429), FakeResp(429)])
        cf_image.generate("p", "/tmp/nope.jpg", 1280, 720, CFG, log=lambda *a: None)
        fake = FakeRequests([])
        cf_image.requests = fake
        self.assertFalse(cf_image.generate("p2", "/tmp/nope2.jpg", 1280, 720, CFG,
                                           log=lambda *a: None))
        self.assertEqual(fake.calls, [])

    def test_second_token_is_used_without_waiting(self):
        payload = {"result": {"image": ""}}     # رد مش صورة: بيتعامل كفشل مؤقت
        fake = FakeRequests([FakeResp(429), FakeResp(200, payload=payload)])
        cf_image.requests = fake
        t0 = time.time()
        ok = cf_image.generate("p", "/tmp/nope.jpg", 1280, 720, CFG, log=lambda *a: None)
        self.assertFalse(ok)
        self.assertLessEqual(len(fake.calls), 3)   # توكنين + محاولة أخيرة قصيرة
        self.assertLess(time.time() - t0, 30.0)

    def test_auth_error_retires_the_token_too(self):
        fake = FakeRequests([FakeResp(401), FakeResp(403)])
        cf_image.requests = fake
        self.assertFalse(cf_image.generate("p", "/tmp/nope.jpg", 1280, 720, CFG,
                                           log=lambda *a: None))
        self.assertTrue(cf_image.off())

    def test_reset_brings_the_tokens_back(self):
        cf_image.requests = FakeRequests([FakeResp(429), FakeResp(429)])
        cf_image.generate("p", "/tmp/nope.jpg", 1280, 720, CFG, log=lambda *a: None)
        self.assertTrue(cf_image.off())
        cf_image.reset()
        self.assertFalse(cf_image.off())

    def test_no_tokens_means_no_network(self):
        fake = FakeRequests([])
        cf_image.requests = fake
        self.assertFalse(cf_image.generate("p", "/tmp/x.jpg", 1280, 720, {},
                                           log=lambda *a: None))
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
