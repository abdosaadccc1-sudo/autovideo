#!/usr/bin/env python3
"""طول السكربت عند الكتابة: يتقاس بالكلمات، ويتعمّق قبل التدقيق مش بعده."""
import contextlib
import io
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

# معاملات مثبتة: الاختبارات دي عن حساب الطول مش عن التعلّم من التاريخ
FIXED = {"length_model_coef": {"chars": 0.059, "words": 0.0, "stops": 0.87,
                               "commas": 0.07}}

from autovideo import history
from autovideo.errors import GeminiTransientError
from autovideo.pipeline import job as J
from autovideo.script import factcheck, writer


def script(words_each=5, n=2):
    return {"topic": "موضوع (Topic)", "title": "عنوان", "description": "وصف",
            "scenes": [{"narration": " ".join(["كلمة"] * words_each),
                        "image_prompt": "x", "search_query": "x"} for _ in range(n)]}


def longer(words_each, n=2):
    return {"scenes": [{"i": i, "narration": " ".join(["كلمة"] * words_each)}
                       for i in range(n)]}


class ExpandScriptTests(unittest.TestCase):
    def test_prompt_forbids_new_claims(self):
        prompts = []

        def gem(p):
            prompts.append(p)
            return longer(40)

        writer.expand_script(script(), 100, 2, gemini_fn=gem, cfg={}, log=lambda m: None)
        self.assertIn("ممنوع تماما إضافة أي معلومة جديدة", prompts[0])
        self.assertIn("أحاديث", prompts[0])
        self.assertIn("أرقام", prompts[0])

    def test_deepened_text_is_applied(self):
        d = script()
        writer.expand_script(d, 100, 2, gemini_fn=lambda p: longer(40), cfg={},
                             log=lambda m: None)
        self.assertEqual(len(d["scenes"][0]["narration"].split()), 40)

    def test_new_numbers_are_rejected(self):
        d = script()
        bad = {"scenes": [{"i": 0, "narration": "كلمة كلمة كلمة كلمة كلمة عام 1990"},
                          {"i": 1, "narration": " ".join(["كلمة"] * 40)}]}
        writer.expand_script(d, 100, 2, gemini_fn=lambda p: bad, cfg={}, log=lambda m: None)
        self.assertNotIn("1990", d["scenes"][0]["narration"])
        self.assertEqual(len(d["scenes"][1]["narration"].split()), 40)

    def test_meaning_change_is_rejected(self):
        d = script()
        bad = {"scenes": [{"i": 0, "narration": "كلام مختلف تماما عن حاجة تانية خالص"},
                          {"i": 1, "narration": " ".join(["كلمة"] * 40)}]}
        writer.expand_script(d, 100, 2, gemini_fn=lambda p: bad, cfg={}, log=lambda m: None)
        self.assertEqual(len(d["scenes"][0]["narration"].split()), 5)


class EnforceLengthTests(unittest.TestCase):
    def test_script_at_target_makes_no_extra_call(self):
        calls = []
        d = script(words_each=70, n=2)          # 140 كلمة >= هدف 133 بالهامش
        writer.enforce_length(d, 1, 2, 70, gemini_fn=lambda p: calls.append(p),
                              cfg=dict(FIXED), log=lambda m: None)
        self.assertEqual(calls, [])

    def test_short_script_is_expanded_and_the_last_attempt_wins(self):
        calls = []

        def gem(p):
            calls.append(p)
            return longer(20 if len(calls) == 1 else 45)

        d = script()
        out = writer.enforce_length(d, 1, 2, 50, gemini_fn=gem, cfg={}, log=lambda m: None)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(out["scenes"][0]["narration"].split()), 45)

    def test_attempts_are_capped(self):
        calls = []
        d = script()
        writer.enforce_length(d, 1, 2, 50,
                              gemini_fn=lambda p: calls.append(p) or longer(20),
                              cfg={"script_expand_attempts": 1}, log=lambda m: None)
        self.assertEqual(len(calls), 1)

    def test_still_short_proceeds_without_raising(self):
        d = script()
        out = writer.enforce_length(d, 1, 2, 50,
                                    gemini_fn=lambda p: longer(6),
                                    cfg={"script_expand_attempts": 1}, log=lambda m: None)
        self.assertIs(out, d)

    def test_plan_and_target_disagreement_is_logged(self):
        logs = []
        d = script(words_each=50, n=2)
        writer.enforce_length(d, 1, 2, 10, gemini_fn=lambda p: {},
                              cfg={}, log=logs.append)
        self.assertTrue(any("plan 20 words" in m for m in logs), logs)

    def test_zero_minutes_is_a_no_op(self):
        calls = []
        writer.enforce_length(script(), 0, 2, 50, gemini_fn=lambda p: calls.append(p),
                              cfg={}, log=lambda m: None)
        self.assertEqual(calls, [])


class HeadroomTests(unittest.TestCase):
    """الكاتب بيكتب زيادة بنسبة الشrink المتوقعة من التدقيق."""

    def test_headroom_raises_the_target(self):
        logs = []
        writer.enforce_length(script(words_each=50, n=2), 1, 2, 50,
                              gemini_fn=lambda p: {}, cfg=dict(FIXED), log=logs.append)
        self.assertTrue(any("target 96 (91 for the duration + 5% fact-check headroom)" in m
                            for m in logs), logs)

    def test_headroom_is_configurable(self):
        logs = []
        writer.enforce_length(script(words_each=50, n=2), 1, 2, 50, gemini_fn=lambda p: {},
                              cfg=dict(FIXED, fact_check_expected_shrink=0.5),
                              log=logs.append)
        self.assertTrue(any("target 182" in m for m in logs), logs)

    def test_a_25_percent_shrink_still_fills_the_length(self):
        from autovideo.pipeline import length as L
        # 6 دقايق: 600 كلمة للهدف، الكاتب بيكتب 800 (هامش 25%)، التدقيق بيشيل 25%
        scenes = [{"narration": " ".join(["كلمة"] * 24)} for _ in range(33)]
        got = L.fit_target(scenes, 360,
                           {"length_model_coef": {"chars": 0.104, "words": 0.0,
                                                  "stops": 1.53, "commas": 0.13}},
                           shrink=0.25)
        self.assertGreaterEqual(got, 360 * 0.8)


class NarrationRuleTests(unittest.TestCase):
    def test_script_prompt_forbids_meta_and_self_argument(self):
        p = writer.script_prompt("head", "topic", 3, 50, "قصة", "")
        self.assertIn("التعليق سرد فقط", p)
        self.assertIn("ممنوع أي كلام عن المصادر", p)
        self.assertIn("فهل نعتبر", p)          # المثال اللي جه في التشغيل
        self.assertIn("سؤال البداية وسؤال النهاية مطلوبين", p)

    def test_expansion_prompts_carry_the_religious_rules(self):
        prompts = []
        writer.expand_script(script(), 100, 2,
                             gemini_fn=lambda p: prompts.append(p) or longer(40),
                             cfg={}, log=lambda m: None)
        self.assertIn("لا تختلق حديثا", prompts[0])
        self.assertIn("اذكر مصدره", prompts[0])

    def test_empty_expansion_logs_the_reason_and_stops(self):
        # باس واحد بس: أي باس بيرجع من غير تغيير بيوقف التوسيع، لأن الإعادة
        # التانية نداء موديل كامل تاني بنفس النتيجة تقريبًا.
        logs = []
        calls = []
        writer.expand_script(script(), 100, 2,
                             gemini_fn=lambda p: calls.append(p) or {"scenes": []},
                             cfg={}, log=logs.append)
        self.assertEqual(len(calls), 1, "باس واحد من غير إعادة")
        self.assertTrue(any("model returned 0 scene(s)" in m for m in logs), logs)
        self.assertTrue(any("changed nothing - stopping" in m for m in logs), logs)
        self.assertTrue(any("gave up after 1 tries" in m for m in logs), logs)

    def test_model_error_is_logged_and_retried(self):
        logs = []
        calls = []

        def boom(p):
            calls.append(p)
            raise RuntimeError("gemini down")

        writer.expand_script(script(), 100, 2, gemini_fn=boom, cfg={}, log=logs.append)
        self.assertEqual(len(calls), 2)
        self.assertTrue(any("model call failed" in m for m in logs), logs)

    def test_rejection_reasons_are_logged(self):
        logs = []
        bad = {"scenes": [{"i": 0, "narration": "كلام مختلف تماما عن حاجة تانية خالص"},
                          {"i": 1, "narration": "كلمة كلمة كلمة كلمة كلمة عام 1990"}]}
        writer.expand_script(script(), 100, 2, gemini_fn=lambda p: bad, cfg={},
                             log=logs.append)
        joined = " ".join(logs)
        self.assertIn("word_recall", joined)
        self.assertIn("new numbers 1990", joined)

    def test_an_attempt_that_applies_nothing_still_logs(self):
        logs = []
        writer.expand_script(script(), 100, 2,
                             gemini_fn=lambda p: {"scenes": [{"i": 0, "narration": "كلمة"}]},
                             cfg={}, log=logs.append)
        self.assertTrue(any("applied 0, rejected 1" in m for m in logs), logs)

    def test_expansion_prompt_forbids_new_questions(self):
        prompts = []
        writer.expand_script(script(), 100, 2,
                             gemini_fn=lambda p: prompts.append(p) or longer(40),
                             cfg={}, log=lambda m: None)
        self.assertIn("ممنوع إضافة أسئلة للمشاهد", prompts[0])


class OrderTests(unittest.TestCase):
    """التعميق لازم يحصل قبل التدقيق، مش بعده."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (history.HIST_FILE, J.config.CUSTOM_FILE)
        history.HIST_FILE = os.path.join(self.tmp.name, "history.json")
        J.config.CUSTOM_FILE = os.path.join(self.tmp.name, "custom_settings.json")
        self.calls = []

    def tearDown(self):
        history.HIST_FILE, J.config.CUSTOM_FILE = self._orig
        self.tmp.cleanup()

    def test_expansion_runs_before_the_fact_check(self):
        orig_w, orig_f = writer.enforce_length, factcheck.fact_check

        def fake_enforce(data, *a, **k):
            self.calls.append("expand")
            return data

        def fake_fact(data, *a, **k):
            self.calls.append("fact")
            return data

        writer.enforce_length = fake_enforce
        factcheck.fact_check = fake_fact
        try:
            J.new_job({}, lambda st: None,
                      custom={"scenes": 2, "minutes": 1, "upload_yt": False},
                      cfg={"scenes": 2, "words": 80, "proofread": False},
                      gemini_fn=lambda p: script(words_each=80, n=2))
        finally:
            writer.enforce_length, factcheck.fact_check = orig_w, orig_f
        self.assertEqual(self.calls, ["expand", "fact"])


if __name__ == "__main__":
    unittest.main()

class _Resp(object):
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.text = json.dumps(self._payload)[:200]

    def json(self):
        return self._payload


def _ok_payload(obj):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]}


class ProviderRotationTests(unittest.TestCase):
    """موديل بيفشل كل محاولاته لازم ينتقل للي بعده، مش يوقف التشغيل."""

    def setUp(self):
        writer.reset_stats()

    def test_failing_model_rotates_and_succeeds(self):
        seen = []

        class Http(object):
            def post(self, url, **kw):
                seen.append(url)
                if "m-b" in url:
                    return _Resp(200, _ok_payload({"ok": 1}))
                return _Resp(500)

        cfg = {"gemini_key": "k", "gemini_model": "m-a", "gemini_fallbacks": ["m-b"]}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            res = writer.gemini("p", cfg=cfg, http=Http(), sleep_fn=lambda s: None)
        self.assertEqual(res, {"ok": 1})
        self.assertEqual(writer.last_model(), "m-b")
        self.assertEqual(writer.call_stats()["models"], ["m-b"])
        self.assertEqual(writer.call_stats()["fails"], 1)
        self.assertTrue(any("m-a" in u for u in seen))
        self.assertTrue(any("m-b" in u for u in seen))
        self.assertIn("rotating to m-b", out.getvalue())

    def test_empty_candidates_raises_transient_not_indexerror(self):
        class Http(object):
            def post(self, url, **kw):
                return _Resp(200, {"candidates": []})

        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(GeminiTransientError) as ctx:
                writer.gemini("p", cfg={"gemini_key": "k", "gemini_model": "m"},
                              http=Http(), sleep_fn=lambda s: None)
        self.assertIn("no candidates", str(ctx.exception))


class UnchangedBatchTests(unittest.TestCase):
    """رد بنفس النص = نداء فاشل، مش كل مشهد مرفوض."""

    def setUp(self):
        writer.reset_stats()

    def test_unchanged_batch_counts_as_a_failure_and_stops(self):
        # رد بنفس النص بيتحسب فشل نداء، والتوسيع بيوقف عليه بدل ما يجرب تاني
        d = script(words_each=5, n=3)
        same = {"scenes": [{"i": i, "narration": d["scenes"][i]["narration"]}
                           for i in range(3)]}
        calls = []
        logs = []

        def gem(p):
            calls.append(1)
            return same

        ok = writer.expand_script(d, 300, 3, gemini_fn=gem, cfg={}, log=logs.append)
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)
        self.assertTrue(any("returned the input unchanged" in m for m in logs))
        self.assertTrue(any("treating as provider failure - stopping" in m for m in logs))
        self.assertFalse(any("rejected 3" in m for m in logs))
        self.assertEqual(writer.call_stats()["fails"], 1)
        self.assertEqual(len(d["scenes"][0]["narration"].split()), 5)


class YieldSummaryTests(unittest.TestCase):
    """سطر الملخص لازم يقول الكلمات والموديلات اللي اشتغلت فعلا."""

    def test_summary_line_reports_words_and_models(self):
        writer.reset_stats()
        d = script(words_each=20, n=2)
        logs = []

        def gem(p):
            writer._note_model("gemini-3.6-flash")
            # 45 كلمة: جوّه سقف النمو (المشهد 20 كلمة والطلب 32، فالحد 48)
            return longer(45)

        writer.enforce_length(d, 1, 2, 50, gemini_fn=gem, cfg={}, log=logs.append)
        lines = [m for m in logs if m.startswith("SCRIPT YIELD")]
        self.assertEqual(len(lines), 1)
        self.assertIn("40 words written", lines[0])
        self.assertIn("90 after expansion", lines[0])
        self.assertIn("gemini-3.6-flash", lines[0])
        self.assertIn("failed call", lines[0])

class GrowthCapTests(unittest.TestCase):
    """التوسيع بيطوّل المشهد، مش يضاعفه: سقف script_expand_max_growth."""

    def test_scene_growing_more_than_half_is_rejected(self):
        d = script(words_each=10, n=2)
        logs = []
        big = {"scenes": [{"i": i, "narration": " ".join(["كلمة"] * 40)}
                          for i in range(2)]}
        ok = writer.expand_script(d, 40, 2, gemini_fn=lambda p: big, cfg={},
                                  log=logs.append)
        self.assertFalse(ok)
        self.assertTrue(any("grew 10 -> 40 words (limit" in m for m in logs), logs)
        self.assertEqual(len(d["scenes"][0]["narration"].split()), 10)

    def test_growth_within_the_limit_is_accepted(self):
        d = script(words_each=10, n=2)
        ok_text = " ".join(["كلمة"] * 25)
        ok = writer.expand_script(d, 40, 2, cfg={}, log=lambda m: None,
                                  gemini_fn=lambda p: {"scenes": [
                                      {"i": 0, "narration": ok_text},
                                      {"i": 1, "narration": ok_text}]})
        self.assertTrue(ok)
        self.assertEqual(len(d["scenes"][0]["narration"].split()), 25)

    def test_the_limit_is_configurable(self):
        d = script(words_each=10, n=2)
        logs = []
        ok_text = " ".join(["كلمة"] * 25)
        ok = writer.expand_script(d, 40, 2, log=logs.append,
                                  cfg={"script_expand_max_growth": 1.0},
                                  gemini_fn=lambda p: {"scenes": [
                                      {"i": 0, "narration": ok_text},
                                      {"i": 1, "narration": ok_text}]})
        self.assertTrue(ok)
