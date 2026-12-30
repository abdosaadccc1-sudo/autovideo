#!/usr/bin/env python3
"""طبقة مزوّدي النص: Gemini الأول، وOpenRouter بديل لما كوتة Gemini تخلص.

السلوك المثبَّت هنا:
- رد Gemini سليم = مفيش أي نداء لـOpenRouter.
- 429 من Gemini = دوران على OpenRouter، وسطر لوج بيقول مين رد وبأنهي موديل.
- 429 من الاتنين = QuotaStop زي النهارده (نكمل بالسكربت اللي معانا).
- مفيش مفتاح OpenRouter = Gemini لوحده، ومفيش أي خطأ زيادة.
- 5xx من Gemini (503/502/500) = عطل مزوّد: دوران على OpenRouter، ولو الاتنين
  واقعين الخطأ المؤقت زي ما هو.
- أي غلط غير الكوتة والـ5xx (محتوى مرفوض، 400) مابيدوّرش على OpenRouter.
"""
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import config, errors, upload_log
from autovideo.errors import GeminiTransientError, PermanentError, QuotaStop
from autovideo.script import providers, writer

SCRIPT = {"topic": "موضوع", "title": "أسرار الكون (٥ حقائق مذهلة عن الفضاء) | معلومات", "scenes": [{"narration": "نص"}]}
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
        providers.reset_down()
        self.addCleanup(errors.reset_quota)
        self.addCleanup(providers.reset_down)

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

    def test_an_invalid_gemini_key_rotates_instead_of_stopping(self):
        # المفتاح الباطل كان بيقتل التشغيل قبل ما يوصل لـOpenRouter أصلاً.
        http = Routed(gemini=[Resp(400, text='{"error": {"status": "API_KEY_INVALID"}}')],
                      openrouter=[or_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("rejected the key", out)
        self.assertIn("rotating to openrouter", out)
        self.assertEqual(len(http.urls("openrouter")), 1)

    def test_a_401_from_gemini_also_rotates(self):
        http = Routed(gemini=[Resp(401, text="unauthenticated")],
                      openrouter=[or_ok()])
        result, _out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(len(http.urls("openrouter")), 1)

    def test_a_gemini_5xx_rotates_to_openrouter_instead_of_killing_the_run(self):
        # 28 ديسمبر 2026: Gemini رجّع 503 مرتين ورا بعض، والبناء وقف وفيه
        # OpenRouter شغال وكوتته فاضية. 5xx عطل مزوّد مش عيب في المحتوى.
        http = Routed(gemini=[Resp(503, text="busy")] * (len(writer.RETRY_DELAYS) + 1),
                      openrouter=[or_ok()])
        result, out, _sleeps = self.call(http)
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("rotating to openrouter", out)
        self.assertEqual(len(http.urls("openrouter")), 1)

    def test_after_a_gemini_5xx_the_next_call_skips_gemini(self):
        first = Routed(gemini=[Resp(503, text="busy")] * (len(writer.RETRY_DELAYS) + 1),
                       openrouter=[or_ok()])
        self.call(first)
        second = Routed(gemini=[gemini_ok()], openrouter=[or_ok()])
        self.call(second)
        self.assertEqual(second.urls("gemini"), [],
                         "المزوّد واقع في التشغيل ده: مفيش محاولات فاشلة تانية")
        self.assertEqual(len(second.urls("openrouter")), 1)

    def test_the_rotation_is_recorded_in_upload_errors(self):
        # لازم يبان بعدين إن الفيديو ده اتكتب بموديل تاني مش بموديل Gemini.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "upload_errors.jsonl")
        http = Routed(gemini=[Resp(503, text="busy")] * (len(writer.RETRY_DELAYS) + 1),
                      openrouter=[or_ok()])
        with mock.patch.object(upload_log, "UPLOAD_LOG", path):
            self.call(http)
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reason"], "SCRIPT VIA OPENROUTER \u2014 Gemini 503")
        self.assertEqual(rows[0]["http_code"], 503)
        self.assertEqual(rows[0]["platform"], "script")

    def test_a_gemini_5xx_without_openrouter_still_fails_transient(self):
        # مفيش مزوّد بديل: نفس الخطأ المؤقت القديم، مش QuotaStop.
        http = Routed(gemini=[Resp(503, text="busy")] * (len(writer.RETRY_DELAYS) + 1))
        exc, _out = self.call_err(http, NO_KEY, exc=GeminiTransientError)
        self.assertIn("Gemini", str(exc))
        self.assertEqual(http.urls("openrouter"), [])

    def test_after_a_rejected_key_the_next_call_skips_gemini(self):
        # المفتاح مش هيرجع سليم في نص التشغيل: كل نداء بعده بيروح على
        # OpenRouter على طول بدل ما يحرق محاولة فاشلة في كل مرحلة.
        first = Routed(gemini=[Resp(401, text="unauthenticated")],
                       openrouter=[or_ok()])
        self.call(first)
        second = Routed(gemini=[gemini_ok()], openrouter=[or_ok()])
        self.call(second)
        self.assertEqual(second.urls("gemini"), [])
        self.assertEqual(len(second.urls("openrouter")), 1)

    def test_an_invalid_key_without_openrouter_still_stops(self):
        # مفيش مزوّد بديل: السلوك القديم، الخطأ بيطلع زي ما هو.
        http = Routed(gemini=[Resp(401, text="unauthenticated")])
        with self.assertRaises(PermanentError):
            self.call(http, NO_KEY)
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
        self.assertEqual(result["title"], "أسرار الكون (٥ حقائق مذهلة عن الفضاء) | معلومات")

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


class RoleTests(Base):
    """توزيع الأدوار: كل دور ليه موديله المجاني، والاسم في الإعدادات."""

    def _run(self, http, fn):
        """نداء حقيقي من غير شبكة: requests.post بيتبدل، وconfig.CFG بالإعدادات."""
        buf = io.StringIO()
        with mock.patch.object(config, "CFG", CFG), \
                mock.patch("requests.post", http.post), \
                mock.patch("time.sleep", lambda s: None):
            with contextlib.redirect_stdout(buf):
                result = fn()
        return result, buf.getvalue()

    def test_each_role_has_its_own_default_model(self):
        self.assertEqual(providers.openrouter_models({}, "script")[0],
                         providers.ROLE_DEFAULTS["script"])
        self.assertEqual(providers.openrouter_models({}, "review")[0],
                         providers.ROLE_DEFAULTS["review"])
        self.assertEqual(providers.openrouter_models({}, "style")[0],
                         providers.ROLE_DEFAULTS["style"])
        self.assertNotEqual(providers.ROLE_DEFAULTS["script"],
                            providers.ROLE_DEFAULTS["review"],
                            "المراجع لازم يكون موديل تاني غير الكاتب")

    def test_a_role_model_is_set_by_name_in_the_config(self):
        cfg = {"review_model": "x/y:free"}
        self.assertEqual(providers.openrouter_models(cfg, "review")[0], "x/y:free")

    def test_the_global_override_still_beats_the_role_default(self):
        cfg = {"openrouter_model": "g/h:free"}
        self.assertEqual(providers.openrouter_models(cfg, "review")[0], "g/h:free")
        cfg = {"openrouter_model": "g/h:free", "review_model": "x/y:free"}
        self.assertEqual(providers.openrouter_models(cfg, "review")[0], "x/y:free")

    def test_each_role_has_its_own_fallback_chain_in_order(self):
        # مسار النص من غير أي موديل VL: موديل رؤية مش بيكتب نثر عربي.
        self.assertEqual(providers.openrouter_models({}, "script"),
                         ["google/gemma-4-31b-it:free",
                          "nvidia/nemotron-3.5-lightning:free",
                          "google/gemma-4-26b-a4b-it:free",
                          "z-ai/glm-5.3:free"])
        self.assertEqual(providers.openrouter_models({}, "review"),
                         ["nvidia/nemotron-3.5-lightning:free",
                          "z-ai/glm-5.3:free",
                          "prime-intellect/intellect-4:free"])
        self.assertEqual(providers.openrouter_models({}, "style"),
                         ["nvidia/nemotron-3.5-lightning:free",
                          "google/gemma-4-26b-a4b-it:free",
                          "prime-intellect/intellect-4:free"])

    def test_a_role_fallback_chain_can_be_set_by_name(self):
        cfg = {"review_fallbacks": ["a/one:free"]}
        self.assertEqual(providers.openrouter_models(cfg, "review"),
                         ["nvidia/nemotron-3.5-lightning:free", "a/one:free"])

    def test_the_global_fallback_list_still_wins(self):
        cfg = {"openrouter_fallbacks": ["g/one:free"]}
        self.assertEqual(providers.openrouter_models(cfg, "review"),
                         ["nvidia/nemotron-3.5-lightning:free", "g/one:free"])

    def test_every_chain_rotates_to_its_second_model(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(429, text="quota"), or_ok()])
        result, _out = self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(http.bodies("openrouter")[1]["model"],
                         "z-ai/glm-5.3:free")

    def test_a_quota_on_a_role_model_rotates_inside_the_role(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[Resp(429, text="quota"), or_ok()])
        result, out = self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(result["topic"], "موضوع")
        bodies = http.bodies("openrouter")
        self.assertEqual(bodies[0]["model"], providers.ROLE_DEFAULTS["review"])
        self.assertEqual(bodies[1]["model"], providers.ROLE_FALLBACKS["review"][0])
        self.assertIn("for role review", out)

    def test_the_script_writer_uses_the_script_model_when_gemini_is_out(self):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        data, out = self._run(
            http, lambda: writer.generate("head", "topic", 2, 20, "short", cfg=CFG))
        self.assertEqual(data["topic"], "موضوع")
        self.assertEqual(http.bodies("openrouter")[0]["model"],
                         providers.ROLE_DEFAULTS["script"])
        self.assertIn("for role script", out)

    def test_the_length_pass_uses_the_style_model(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[or_ok({"scenes": []})])
        self._run(http, lambda: writer.expand_scenes(["نص قديم"], {0: 20}, cfg=CFG))
        self.assertEqual(http.bodies("openrouter")[0]["model"],
                         providers.ROLE_DEFAULTS["style"])

    def test_the_proofread_pass_uses_the_style_model(self):
        http = Routed(gemini=[Resp(429, text="quota")],
                      openrouter=[or_ok({"scenes": [{"narration": "نص"}]})])
        data = {"title": "t", "scenes": [{"narration": "نص"}]}
        self._run(http, lambda: writer.proofread(data, cfg=dict(CFG, proofread=True)))
        self.assertEqual(http.bodies("openrouter")[0]["model"],
                         providers.ROLE_DEFAULTS["style"])

    def test_the_answering_model_is_recorded_per_role(self):
        http = Routed(gemini=[Resp(429, text="quota")], openrouter=[or_ok()])
        self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(writer.call_stats()["roles"],
                         {"review": providers.ROLE_DEFAULTS["review"]})


class RoleProviderPreferenceTests(Base):
    """مين يبدأ لكل دور: الكتابة Gemini، والمراجعة والتنقيح OpenRouter."""

    def _run(self, http, fn):
        buf = io.StringIO()
        with mock.patch.object(config, "CFG", CFG), \
                mock.patch("requests.post", http.post), \
                mock.patch("time.sleep", lambda s: None):
            with contextlib.redirect_stdout(buf):
                result = fn()
        return result, buf.getvalue()

    def test_review_starts_on_openrouter_even_when_gemini_is_healthy(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[or_ok()])
        result, out = self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(http.urls("gemini"), [], "المراجعة مش لازم تلمس Gemini وهو سليم")
        self.assertEqual(http.bodies("openrouter")[0]["model"],
                         providers.ROLE_DEFAULTS["review"])
        self.assertIn("TEXT: openrouter answered", out)
        self.assertIn("for role review", out)

    def test_the_style_pass_starts_on_openrouter_too(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[or_ok({"scenes": []})])
        self._run(http, lambda: writer.expand_scenes(["نص"], {0: 20}, cfg=CFG))
        self.assertEqual(http.urls("gemini"), [])
        self.assertEqual(http.bodies("openrouter")[0]["model"],
                         providers.ROLE_DEFAULTS["style"])

    def test_the_writer_still_starts_on_gemini(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[or_ok()])
        result, out = self._run(http, lambda: writer.for_role("script")("prompt"))
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(http.urls("openrouter"), [])
        self.assertIn("TEXT: gemini answered", out)

    def test_an_openrouter_failure_falls_back_to_gemini_and_keeps_going(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[Resp(429, text="quota"),
                                                        Resp(429, text="quota")])
        result, out = self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(result["topic"], "موضوع")
        self.assertIn("falling back to gemini", out)
        self.assertIn("TEXT: gemini answered", out)

    def test_a_role_that_failed_goes_straight_to_gemini_next_time(self):
        http = Routed(gemini=[gemini_ok(), gemini_ok()],
                      openrouter=[Resp(429, text="quota"), Resp(429, text="quota")])
        self._run(http, lambda: writer.for_role("review")("prompt"))
        calls_after_first = len(http.urls("openrouter"))
        self._run(http, lambda: writer.for_role("review")("prompt"))
        self.assertEqual(len(http.urls("openrouter")), calls_after_first,
                         "الدور اللي وقع مايتحاولش تاني في نفس التشغيل")
        self.assertEqual(providers.down_roles(), {"review"})

    def test_a_bad_key_marks_every_role_down(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[Resp(401, text="bad key")])
        self._run(http, lambda: writer.for_role("style")("prompt"))
        self.assertEqual(providers.down_roles(), set(providers.ROLE_PROVIDERS))

    def test_no_key_means_gemini_first_for_every_role(self):
        http = Routed(gemini=[gemini_ok()])
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            result, out = self._run(http, lambda: writer.for_role("review", NO_KEY)(
                "prompt"))
        self.assertEqual(result["topic"], "موضوع")
        self.assertEqual(http.urls("openrouter"), [])
        self.assertIn("TEXT: gemini answered", out)

    def test_the_preference_is_set_by_name_in_the_config(self):
        http = Routed(gemini=[gemini_ok()], openrouter=[or_ok({"scenes": []})])
        cfg = dict(CFG, style_provider="gemini")
        self._run(http, lambda: writer.expand_scenes(["نص"], {0: 20}, cfg=cfg))
        self.assertEqual(http.urls("openrouter"), [])
        self.assertEqual(providers.role_provider("style", cfg), "gemini")
        self.assertEqual(providers.role_provider("style", {}), "openrouter")


class BudgetTests(Base):
    """ميزانية OpenRouter المجانية: سطر في اللوج، وتحذير قبل ما تخلص."""

    class _Resp:
        def __init__(self, used=None, limit=None, boom=False):
            self.used, self.limit, self.boom = used, limit, boom

        def json(self):
            if self.boom:
                raise ValueError("no json")
            data = {}
            if self.used is not None:
                data["free_model_daily_requests"] = {"used": self.used,
                                                    "limit": self.limit}
            return {"data": data}

    def _http(self, resp):
        calls = []

        def get(url, **kw):
            calls.append((url, kw))
            if isinstance(resp, Exception):
                raise resp
            return resp
        return type("H", (), {"get": staticmethod(get), "calls": calls})

    def test_the_budget_line_names_used_and_limit(self):
        lines = []
        providers.log_budget(log=lines.append, cfg=CFG,
                             http=self._http(self._Resp(12, 50)), where="build start")
        self.assertEqual(lines, ["OPENROUTER BUDGET: used 12 of 50 free requests today"
                                 " (build start)"])

    def test_the_warning_lands_at_80_percent_used(self):
        lines = []
        providers.log_budget(log=lines.append, cfg=CFG,
                             http=self._http(self._Resp(40, 50)))
        self.assertTrue(any("80%" in x and "10 left" in x for x in lines), lines)
        # وقبل كده مفيش تحذير: بنتكلم وفيها لسه مساحة
        lines = []
        providers.log_budget(log=lines.append, cfg=CFG,
                             http=self._http(self._Resp(39, 50)))
        self.assertFalse(any("left" in x for x in lines), lines)

    def test_an_unknown_budget_is_not_an_error(self):
        lines = []
        providers.log_budget(log=lines.append, cfg=CFG,
                             http=self._http(RuntimeError("offline")))
        self.assertEqual(lines, ["OPENROUTER BUDGET: unknown"])

    def test_no_key_means_no_request_at_all(self):
        http = self._http(self._Resp(1, 50))
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            used, limit = providers.free_budget(NO_KEY, http)
        self.assertEqual((used, limit), (None, None))
        self.assertEqual(http.calls, [])


class CallBudgetTests(unittest.TestCase):
    """الميزانية في المكان اللي كل نداء بيعدي عليه، مش عند المتصل.

    طول الليل النداء اللي بيسيب السوكيت مفتوح ويقطّر الرد عدّى الميزانية من
    غير ما يرمي Timeout، والمرحلة قعدت دقايق. فالسقف بقى على الساعة.
    """

    def setUp(self):
        writer.reset_stats()
        errors.reset_quota()
        self.addCleanup(errors.reset_quota)

    class Slow:
        """مزوّد بيرد بعد ثانيتين، وبيتسجل إنه اتنداء."""

        def __init__(self):
            self.calls = []

        def post(self, url, **kw):
            self.calls.append(kw)
            time.sleep(2.0)
            return or_ok()

    def test_a_call_that_forgot_the_deadline_still_gets_the_budget(self):
        http = self.Slow()
        with mock.patch.object(providers, "OPENROUTER_BUDGETS", {"style": 0.3}):
            t0 = time.monotonic()
            with self.assertRaises(providers.OpenRouterTimeout):
                providers.openrouter("prompt", CFG, http, lambda s: None,
                                     log=lambda *a, **k: None, role="style")
            elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 1.5)
        self.assertEqual(len(http.calls), 1)

    def test_each_role_has_its_own_call_budget(self):
        """السقف بيقتل النداء المعلّق مش الكبير: المراجعة 90، التنقيح 30، الكاتب 60."""
        self.assertEqual(providers.openrouter_budget("review"), 90.0)
        self.assertEqual(providers.openrouter_budget("style"), 30.0)
        self.assertEqual(providers.openrouter_budget("script"), 60.0)
        self.assertEqual(providers.openrouter_budget(""), providers.OPENROUTER_BUDGET)
        self.assertEqual(providers.openrouter_budget(None), providers.OPENROUTER_BUDGET)

    def test_a_fast_answer_without_a_deadline_is_untouched(self):
        http = Routed(openrouter=[or_ok()])
        result = providers.openrouter("prompt", CFG, http, lambda s: None,
                                      log=lambda *a, **k: None, role="style")
        self.assertEqual(result["topic"], "موضوع")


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

class TashkeelTests(unittest.TestCase):
    def test_the_prompt_asks_for_a_story_not_a_picture(self):
        from autovideo.script import writer
        p = writer.script_prompt("HEAD", "TOPIC", 6, 40, "story")
        self.assertIn("حكاية مش وصف صورة", p)
        self.assertIn("مشكولاً", p)

    def test_ratio_counts_harakat(self):
        from autovideo.script.writer import tashkeel_ratio
        self.assertGreater(tashkeel_ratio("كَتَبَ الوَلَدُ"), 0.5)
        self.assertEqual(tashkeel_ratio("كتب الولد"), 0.0)
