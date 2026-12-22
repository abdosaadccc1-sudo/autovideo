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

    def post(self, url, headers=None, files=None, timeout=None):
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
#!/usr/bin/env python3
"""media/cf_image.py: التوكنات، والـ 429، والأخطاء النهائية، وحفظ الصورة."""
import io
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.media import cf_image, providers


def jpeg_bytes(size=(64, 64)):
    from PIL import Image
    buf = io.BytesIO()
    Image.linear_gradient("L").resize(size).convert("RGB").save(buf, format="JPEG")
    return buf.getvalue()


class FakeResp:
    def __init__(self, code=200, content=b"", ctype="image/jpeg", headers=None, text=""):
        self.status_code = code
        self.ok = 200 <= code < 300
        self.content = content
        self.headers = dict({"content-type": ctype}, **(headers or {}))
        self.text = text

    def json(self):
        return {}


class FakeHTTP:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **k):
        self.calls.append(url)
        return self.responses.pop(0)


CFG = {"cf_token": "tok", "cf_account": "acc"}


class PoolTests(unittest.TestCase):
    def test_pool_reads_single_and_list(self):
        self.assertEqual(cf_image.pool(CFG), [("tok", "acc")])
        both = dict(CFG, cf_pool=[{"token": "t2", "account": "a2"},
                                  {"token": "tok", "account": "acc"}])
        self.assertEqual(cf_image.pool(both), [("t2", "a2"), ("tok", "acc")])

    def test_empty_config_means_no_generation(self):
        self.assertEqual(cf_image.pool({}), [])
        self.assertFalse(cf_image.generate("p", "/tmp/x.jpg", 10, 10, {}))


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "img.jpg")
        self._orig = (cf_image.requests, cf_image.time, dict(cf_image._cooldown),
                      dict(cf_image._fails), dict(cf_image._state))
        cf_image.time = type("T", (), {"time": staticmethod(lambda: 1000.0),
                                       "sleep": staticmethod(lambda s: None)})
        cf_image._cooldown.clear()
        cf_image._fails.clear()

    def tearDown(self):
        (cf_image.requests, cf_image.time, _c, _f, _s) = self._orig
        cf_image._cooldown.update(_c)
        cf_image._fails.update(_f)
        cf_image._state.update(_s)
        self.tmp.cleanup()

    def test_success_saves_a_resized_image(self):
        cf_image.requests = FakeHTTP([FakeResp(200, jpeg_bytes())])
        ok = cf_image.generate("a desert", self.path, 640, 360, CFG, log=lambda m: None)
        self.assertTrue(ok)
        self.assertTrue(os.path.getsize(self.path) > 5000)
        from PIL import Image
        with Image.open(self.path) as im:
            self.assertEqual(im.size, (640, 360))

    def test_429_cools_the_token_down_and_retries(self):
        http = FakeHTTP([FakeResp(429, headers={"Retry-After": "30"}),
                         FakeResp(200, jpeg_bytes())])
        cf_image.requests = http
        ok = cf_image.generate("p", self.path, 640, 360, CFG, log=lambda m: None)
        self.assertTrue(ok)
        self.assertEqual(len(http.calls), 2)
        # النجاح بيصفّر عدّاد الـ 429، بس التوكن كان اتأخر فعلاً بعد أول 429
        self.assertGreater(cf_image._cooldown.get(0, 0), 1000.0)
        self.assertEqual(cf_image._fails.get(0, 0), 0)

    def test_auth_error_rests_the_token_and_gives_up(self):
        # التوكن الوحيد بياخد راحة ساعة، فكل المحاولات بتفشل وبيستسلم
        http = FakeHTTP([FakeResp(401, ctype="application/json")] * 8)
        cf_image.requests = http
        self.assertFalse(cf_image.generate("p", self.path, 640, 360, CFG, log=lambda m: None))
        self.assertGreater(cf_image._cooldown[0], 1000.0)
        self.assertFalse(os.path.exists(self.path))

    def test_bad_request_is_final(self):
        http = FakeHTTP([FakeResp(400, ctype="application/json", text="bad prompt")])
        cf_image.requests = http
        self.assertFalse(cf_image.generate("p", self.path, 640, 360, CFG, log=lambda m: None))
        self.assertEqual(len(http.calls), 1, "a 400 is not retried")

    def test_tiny_image_is_rejected(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (8, 8), (1, 2, 3)).save(buf, format="JPEG")
        cf_image.requests = FakeHTTP([FakeResp(200, buf.getvalue())])
        self.assertFalse(cf_image.generate("p", self.path, 640, 360, CFG, log=lambda m: None))
        self.assertFalse(os.path.exists(self.path))


class ProviderTests(unittest.TestCase):
    def test_providers_carry_cf_and_fallback(self):
        p = providers.build(cfg={"cf_token": "t", "cf_account": "a"},
                            work=tempfile.gettempdir(), scenes=[{"image_prompt": "x"}])
        self.assertTrue(callable(p["cf_image"]))
        self.assertTrue(callable(p["ai_shots_fallback"]))
        self.assertIsNone(p["image"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
