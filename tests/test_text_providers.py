#!/usr/bin/env python3
"""طبقة مزوّدي النص: Gemini الأول، وOpenRouter بديل لما كوتة Gemini تخلص.

السلوك المثبَّت هنا:
- رد Gemini سليم = مفيش أي نداء لـOpenRouter.
- 429 من Gemini = دوران على OpenRouter، وسطر لوج بيقول مين رد وبأنهي موديل.
- 429 من الاتنين = QuotaStop زي النهارده (نكمل بالسكربت اللي معانا).
- مفيش مفتاح OpenRouter = Gemini لوحده، ومفيش أي خطأ زيادة.
- أي غلط غير الكوتة (مفتاح غلط، 400) مابيدوّرش على OpenRouter.
"""
import contextlib
import io
import json
import os
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import errors
from autovideo.errors import PermanentError, QuotaStop
from autovideo.script import providers, writer

SCRIPT = {"topic": "موضوع", "title": "عنوان", "scenes": [{"narration": "نص"}]}
CFG = {"gemini_key": "k", "gemini_model": "m1", "openrouter_key": "or"}
NO_KEY = {"gemini_key": "k", "gemini_model": "m1"}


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


def gemini_ok(payload=None):
    text = json.dumps(payload if payload is not None else SCRIPT)
    return Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def or_ok(payload=None, content=None):
    body = content if content is not None else json.dumps(
        payload if payload is not None else SCRIPT)
    return Resp(200, {"choices": [{"message": {"content": body}}]})


class Routed:
    """بديل requests: كل مزوّد ليه طابور ردود، والنداءات بتتسجل بالترتيب."""

    def __init__(self, gemini=(), openrouter=()):
        self.queues = {"gemini": list(gemini), "openrouter": list(openrouter)}
        self.calls = []

    def post(self, url, **kw):
        which = "openrouter" if "openrouter.ai" in url else "gemini"
        self.calls.append((which, url, kw.get("json") or {}, kw.get("headers") or {}))
        queue = self.queues[which]
        r = queue.pop(0) if queue else Resp(500, text="no more responses")
        if isinstance(r, Exception):
            raise r
        return r

    def urls(self, which):
        return [c[1] for c in self.calls if c[0] == which]

    def bodies(self, which):
        return [c[2] for c in self.calls if c[0] == which]


class Base(unittest.TestCase):
    def setUp(self):
        writer.reset_stats()
        errors.reset_quota()
        self.addCleanup(errors.reset_quota)

    def call(self, http, cfg=None, sleeps=None):
        sleeps = [] if sleeps is None else sleeps
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = writer.gemini("prompt", cfg or CFG, http, sleeps.append)
        return result, buf.getvalue(), sleeps

    def call_err(self, http, cfg=None, exc=QuotaStop):
        """نفس النداء لكن متوقع يرمي: بيرجع (الاستثناء، اللوج)."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(exc) as ctx:
                writer.gemini("prompt", cfg or CFG, http, lambda s: None)
        return ctx.exception, buf.getvalue()


class GeminiFirstTests(Base):
    def test_a_good_gemini_answer_never_calls_openrouter(self):
        http = Routed(gemini=[gemini_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(http.urls("openrouter"), [])
        self.assertIn("TEXT: gemini answered", out)

    def test_a_gemini_permanent_error_does_not_rotate(self):
        http = Routed(gemini=[Resp(400, text="bad request")])
        with self.assertRaises(PermanentError):
            self.call(http)
        self.assertEqual(http.urls("openrouter"), [])


class RotationTests(Base):
    def test_a_gemini_quota_rotates_and_logs_the_provider(self):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("rotating to openrouter", out)
        self.assertIn("TEXT: openrouter answered (%s)"
                      % providers.DEFAULT_OPENROUTER_MODEL, out)
        self.assertEqual(len(http.urls("openrouter")), 1)

    def test_the_model_the_prompt_and_the_key_reach_the_request(self):
        cfg = dict(CFG, openrouter_model="google/gemma-4-31b-it:free")
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        self.call(http, cfg)
        body = http.bodies("openrouter")[0]
        headers = [c[3] for c in http.calls if c[0] == "openrouter"][0]
        self.assertEqual(body["model"], "google/gemma-4-31b-it:free")
        self.assertEqual(body["messages"], [{"role": "user", "content": "prompt"}])
        self.assertEqual(headers["Authorization"], "Bearer or")

    def test_both_exhausted_stops_the_way_it_does_today(self):
        # 429 على موديلين OpenRouter الاتنين: مفيش مزوّد فضل
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(429, text="quota"), Resp(429, text="quota")])
        _exc, out = self.call_err(http)
        self.assertIn("both providers out of quota", out)
        self.assertTrue(errors.quota_exhausted())

    def test_a_good_openrouter_answer_clears_the_quota_note(self):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        self.call(http)
        self.assertFalse(errors.quota_exhausted(),
                         "OpenRouter رد، فالخطوات اللي بعدها مش لازم تقف")

    def test_a_broken_openrouter_continues_short_instead_of_killing_the_run(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(401, text="bad key")])
        exc, out = self.call_err(http)
        self.assertIn("continuing short", out)
        self.assertIn("OpenRouter failed after Gemini quota", str(exc))


class NoKeyTests(Base):
    def test_no_key_means_gemini_only_and_no_extra_error(self):
        http = Routed(gemini=[Resp(429, text="quota")])
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            exc, out = self.call_err(http, NO_KEY)
        self.assertIn("Gemini quota exhausted", str(exc))
        self.assertNotIn("rotating to openrouter", out)
        self.assertEqual(http.urls("openrouter"), [])

    def test_a_key_in_the_environment_is_enough(self):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "envkey"}):
            result, out, _sleeps = self.call(http, NO_KEY)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("TEXT: openrouter answered", out)

    def test_the_second_config_name_works_too(self):
        cfg = {"gemini_key": "k", "gemini_model": "m1", "openrouter_api_key": "alt"}
        self.assertEqual(providers.openrouter_key(cfg), "alt")


class OpenRouterClientTests(Base):
    def _rotate(self, responses, cfg=None):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=responses)
        return self.call(http, cfg)

    def test_fenced_json_is_accepted(self):
        fenced = "```json\n" + json.dumps(SCRIPT, ensure_ascii=False) + "\n```"
        result, _out, _sleeps = self._rotate([or_ok(content=fenced)])
        self.assertEqual(result["title"], "عنوان")

    def test_a_transient_error_is_retried_before_giving_up(self):
        result, out, sleeps = self._rotate([Resp(503, text="busy"), or_ok()])
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(sleeps, [3])
        self.assertIn("OpenRouter retry 1/3", out)

    def test_json_mode_is_dropped_when_the_model_refuses_it(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(400, text="response_format not supported"),
                                  or_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("retrying without JSON mode", out)
        bodies = http.bodies("openrouter")
        self.assertIn("response_format", bodies[0])
        self.assertNotIn("response_format", bodies[1])

    def test_a_retired_model_rotates_to_the_next_one(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(404, text="no such model"), or_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("not available (HTTP 404)", out)
        self.assertIn(providers.DEFAULT_OPENROUTER_FALLBACKS[0], out)

    def test_the_model_list_is_configurable(self):
        cfg = dict(CFG, openrouter_model="a/one:free", openrouter_fallbacks=["b/two:free"])
        self.assertEqual(providers.openrouter_models(cfg), ["a/one:free", "b/two:free"])

    def test_an_empty_fallback_list_means_one_model_only(self):
        cfg = dict(CFG, openrouter_model="a/one:free", openrouter_fallbacks=[])
        self.assertEqual(providers.openrouter_models(cfg), ["a/one:free"])

    def test_the_default_model_is_a_free_variant(self):
        self.assertTrue(providers.DEFAULT_OPENROUTER_MODEL.endswith(":free"))


class CiConfigTests(unittest.TestCase):
    def test_the_openrouter_secret_lands_on_the_config_key(self):
        from autovideo import ci_config
        merged, applied = ci_config.merge({}, {"OPENROUTER_API_KEY": "sk-or-x"},
                                          log=lambda m: None)
        self.assertEqual(merged["openrouter_key"], "sk-or-x")
        self.assertIn("OPENROUTER_API_KEY", applied)

    def test_an_empty_secret_leaves_the_config_alone(self):
        from autovideo import ci_config
        merged, applied = ci_config.merge({"openrouter_key": "keep"},
                                          {"OPENROUTER_API_KEY": ""}, log=lambda m: None)
        self.assertEqual(merged["openrouter_key"], "keep")
        self.assertEqual(applied, [])


if __name__ == "__main__":
    unittest.main()
