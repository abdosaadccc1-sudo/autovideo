#!/usr/bin/env python3
"""طول السكربت عند الكتابة: يتقاس بالكلمات، ويتعمّق قبل التدقيق مش بعده."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import history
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
                              cfg={}, log=lambda m: None)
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
                              gemini_fn=lambda p: {}, cfg={}, log=logs.append)
        self.assertTrue(any("target 133 (100 for the duration + 25% fact-check headroom)" in m
                            for m in logs), logs)

    def test_headroom_is_configurable(self):
        logs = []
        writer.enforce_length(script(words_each=50, n=2), 1, 2, 50, gemini_fn=lambda p: {},
                              cfg={"fact_check_expected_shrink": 0.5}, log=logs.append)
        self.assertTrue(any("target 200" in m for m in logs), logs)

    def test_a_25_percent_shrink_still_fills_the_length(self):
        from autovideo.pipeline import length as L
        # 6 دقايق: 600 كلمة للهدف، الكاتب بيكتب 800 (هامش 25%)، التدقيق بيشيل 25%
        scenes = [{"narration": " ".join(["كلمة"] * 24)} for _ in range(33)]
        got = L.fit_target(scenes, 360, {}, shrink=0.25)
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

    def test_empty_expansion_logs_the_reason_and_retries_once(self):
        logs = []
        calls = []
        writer.expand_script(script(), 100, 2,
                             gemini_fn=lambda p: calls.append(p) or {"scenes": []},
                             cfg={}, log=logs.append)
        self.assertEqual(len(calls), 2, "محاولة + إعادة واحدة")
        self.assertTrue(any("model returned 0 scene(s)" in m for m in logs), logs)
        self.assertTrue(any("retrying once" in m for m in logs), logs)
        self.assertTrue(any("gave up after 2 tries" in m for m in logs), logs)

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
                      cfg={"scenes": 2, "words": 50, "proofread": False},
                      gemini_fn=lambda p: script(words_each=50, n=2))
        finally:
            writer.enforce_length, factcheck.fact_check = orig_w, orig_f
        self.assertEqual(self.calls, ["expand", "fact"])


if __name__ == "__main__":
    unittest.main()
