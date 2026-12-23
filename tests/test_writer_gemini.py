#!/usr/bin/env python3
"""writer.gemini: إعادة المحاولة عند الخطأ المؤقت، والفشل الفوري عند الخطأ الدائم.

الخلفية: رد 503 واحد من جوجل كان بيوقف التشغيل كله، لأن الموديل الواحد بيخلص
محاولاته وبعدها مفيش سلسلة بديلة مضبوطة. الاختبارات دي بتثبّت السلوك:
- 503 مرة واحدة وبعدها نجاح = سيناريو عادي.
- 503 على كل المحاولات = فشل واضح بيسمّي الموديل.
- 400 = فشل فوري من غير أي إعادة.
"""
import contextlib
import io
import json
import unittest

import helpers  # noqa: F401

import requests

from autovideo.errors import GeminiTransientError, PermanentError, QuotaStop
from autovideo.script import writer

SCRIPT = {"topic": "موضوع", "title": "عنوان", "scenes": [{"narration": "نص"}]}
CFG = {"gemini_key": "k", "gemini_model": "m1"}


class Resp:
    def __init__(self, code=200, payload=None, text=""):
        self.status_code = code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP %s" % self.status_code)


def ok(payload=None):
    text = json.dumps(payload if payload is not None else SCRIPT)
    return Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


class FakeHTTP:
    """بديل requests: بيرد بالردود بالترتيب ويسجّل عناوين النداءات."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kw):
        self.calls.append(url)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def model_of(url):
    return url.split("/models/")[1].split(":")[0]


class RetryTests(unittest.TestCase):
    def run_gemini(self, http, cfg=None, sleeps=None):
        sleeps = [] if sleeps is None else sleeps
        return writer.gemini("prompt", cfg or CFG, http, sleeps.append), sleeps

    def test_503_then_success_returns_the_script(self):
        http = FakeHTTP(Resp(503, text="busy"), ok())
        result, sleeps = self.run_gemini(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(sleeps, [3])
        self.assertEqual(len(http.calls), 2)

    def test_every_attempt_failing_names_the_model(self):
        http = FakeHTTP(*[Resp(503, text="busy")] * 4)
        with self.assertRaises(GeminiTransientError) as cm:
            self.run_gemini(http)
        self.assertIn("m1", str(cm.exception))
        self.assertEqual(len(http.calls), 4)
        self.assertEqual(http.responses, [])

    def test_backoff_grows_between_retries(self):
        http = FakeHTTP(*[Resp(502, text="bad gateway")] * 4)
        sleeps = []
        with self.assertRaises(GeminiTransientError):
            writer.gemini("prompt", CFG, http, sleeps.append)
        self.assertEqual(sleeps, list(writer.RETRY_DELAYS))

    def test_connection_error_is_retried(self):
        http = FakeHTTP(requests.ConnectionError("connection reset"), ok())
        result, sleeps = self.run_gemini(http)
        self.assertEqual(result["title"], "عنوان")
        self.assertEqual(sleeps, [3])

    def test_malformed_response_is_retried(self):
        http = FakeHTTP(Resp(200, {"candidates": []}), ok())
        result, sleeps = self.run_gemini(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(sleeps, [3])

    def test_one_log_line_per_retry(self):
        http = FakeHTTP(Resp(503), Resp(504), ok())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_gemini(http)
        lines = [l for l in out.getvalue().splitlines() if "Gemini retry" in l]
        self.assertEqual(len(lines), 2)
        self.assertIn("m1", lines[0])
        self.assertIn("1/%d" % len(writer.RETRY_DELAYS), lines[0])


class PermanentTests(unittest.TestCase):
    def test_400_fails_at_once_without_retrying(self):
        http = FakeHTTP(Resp(400, text="bad request"))
        sleeps = []
        with self.assertRaises(PermanentError):
            writer.gemini("p", CFG, http, sleeps.append)
        self.assertEqual(len(http.calls), 1)
        self.assertEqual(sleeps, [])

    def test_401_and_403_are_permanent(self):
        for code in (401, 403):
            http = FakeHTTP(Resp(code, text="no"))
            with self.assertRaises(PermanentError):
                writer.gemini("p", CFG, http, lambda s: None)
            self.assertEqual(len(http.calls), 1)

    def test_missing_key_fails_without_any_request(self):
        http = FakeHTTP()
        with self.assertRaises(PermanentError):
            writer.gemini("p", {}, http, lambda s: None)
        self.assertEqual(http.calls, [])

    def test_placeholder_key_is_rejected(self):
        http = FakeHTTP()
        with self.assertRaises(PermanentError):
            writer.gemini("p", {"gemini_key": writer.PLACEHOLDER_KEY}, http, lambda s: None)
        self.assertEqual(http.calls, [])

    def test_quota_stops_at_once(self):
        http = FakeHTTP(Resp(429, text="quota"))
        with self.assertRaises(QuotaStop):
            writer.gemini("p", CFG, http, lambda s: None)
        self.assertEqual(len(http.calls), 1)


class FallbackChainTests(unittest.TestCase):
    CFG2 = {"gemini_key": "k", "gemini_model": "m1", "gemini_fallbacks": ["m2"]}

    def test_second_model_is_used_after_the_first_exhausts_its_attempts(self):
        http = FakeHTTP(*([Resp(503)] * (len(writer.RETRY_DELAYS) + 1)), ok())
        result = writer.gemini("p", self.CFG2, http, lambda s: None)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(model_of(http.calls[0]), "m1")
        self.assertEqual(model_of(http.calls[-1]), "m2")
        self.assertEqual(len(http.calls), len(writer.RETRY_DELAYS) + 2)

    def test_unknown_model_moves_to_the_next_one(self):
        http = FakeHTTP(Resp(404, text="not found"), ok())
        result = writer.gemini("p", self.CFG2, http, lambda s: None)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual([model_of(u) for u in http.calls], ["m1", "m2"])

    def test_all_models_unknown_is_permanent(self):
        http = FakeHTTP(Resp(404, text="not found"))
        with self.assertRaises(PermanentError) as cm:
            writer.gemini("p", {"gemini_key": "k", "gemini_model": "m1"}, http, lambda s: None)
        self.assertIn("m1", str(cm.exception))
        self.assertEqual(len(http.calls), 1)

    def test_quota_on_the_first_model_rotates_to_the_fallback(self):
        buf = io.StringIO()
        http = FakeHTTP(Resp(429, text="quota"), ok())
        with contextlib.redirect_stdout(buf):
            result = writer.gemini("p", self.CFG2, http, lambda s: None)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual([model_of(u) for u in http.calls], ["m1", "m2"])
        self.assertIn("out of quota", buf.getvalue())
        self.assertIn("answered from model m2", buf.getvalue())

    def test_quota_on_every_model_raises_quota_stop(self):
        http = FakeHTTP(Resp(429, text="quota"), Resp(429, text="quota"))
        with self.assertRaises(QuotaStop) as cm:
            writer.gemini("p", self.CFG2, http, lambda s: None)
        self.assertIn("m1", str(cm.exception))
        self.assertIn("m2", str(cm.exception))
        self.assertEqual(len(http.calls), 2)      # محاولة واحدة لكل موديل، مفيش إعادة

    def test_quota_after_a_missing_model_still_raises_quota_stop(self):
        http = FakeHTTP(Resp(404, text="not found"), Resp(429, text="quota"))
        with self.assertRaises(QuotaStop):
            writer.gemini("p", self.CFG2, http, lambda s: None)

    def test_a_permanent_error_on_the_first_model_does_not_fall_through(self):
        http = FakeHTTP(Resp(403, text="forbidden"), ok())
        with self.assertRaises(PermanentError):
            writer.gemini("p", self.CFG2, http, lambda s: None)
        self.assertEqual(len(http.calls), 1)


if __name__ == "__main__":
    unittest.main()
