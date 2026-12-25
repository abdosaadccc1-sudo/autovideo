#!/usr/bin/env python3
"""script/factcheck.py: الشكل المطلوب، ورفض الردود الغلط، وتسجيل المراجع."""
import contextlib
import io
import json
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.errors import PermanentError, QuotaStop
from autovideo.script import factcheck


def data():
    return {"topic": "الأهرامات (Egyptian pyramids)", "title": "عنوان",
            "description": "وصف",
            "scenes": [{"narration": "مشهد أول عن الأهرامات"},
                       {"narration": "مشهد تاني عن الأهرامات"}]}


class FactCheckV1Tests(unittest.TestCase):
    def test_corrections_are_applied(self):
        def gem(p):
            return {"title": "عنوان مصحح", "description": "وصف مصحح",
                    "scenes": [{"narration": "أ"}, {"narration": "ب"}],
                    "changes": ["غيرنا حاجة"]}
        out = factcheck.fact_check_v1(data(), gem, cfg={})
        self.assertEqual(out["title"], "عنوان مصحح")
        self.assertEqual([s["narration"] for s in out["scenes"]], ["أ", "ب"])

    def test_malformed_reply_is_retried_then_skipped(self):
        # رد ناقص المشاهد = نداء فاشل: بيتعاد، وبعدها بنكمل بالنص زي ما هو
        calls = []
        def gem(p):
            calls.append(1)
            return {"scenes": [{"narration": "أ"}], "title": "س"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check_v1(data(), gem, cfg={})
        self.assertEqual(len(calls), 3, "محاولة + إعادتين افتراضيًا")
        self.assertIn("1 of 2 scenes returned - retrying", buf.getvalue())
        self.assertIn("FACTCHECK SKIPPED", buf.getvalue())
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")
        self.assertEqual(out["title"], "عنوان")
        self.assertIn("fact_check_skipped", out)

    def test_malformed_reply_then_a_good_one_is_applied(self):
        answers = [{"scenes": []},
                   {"scenes": [{"narration": "أ"}, {"narration": "ب"}], "title": "س"}]
        out = factcheck.fact_check_v1(data(), lambda p: answers.pop(0), cfg={})
        self.assertEqual([x["narration"] for x in out["scenes"]], ["أ", "ب"])

    def test_retry_count_is_configurable(self):
        calls = []
        def gem(p):
            calls.append(1)
            return {"scenes": []}
        with contextlib.redirect_stdout(io.StringIO()):
            factcheck.fact_check_v1(data(), gem, cfg={"fact_check_retries": 0})
        self.assertEqual(len(calls), 1)

    def test_wrong_length_is_tolerated_when_not_strict(self):
        def gem(p):
            return {"scenes": [{"narration": "أ"}], "title": "س"}
        with contextlib.redirect_stdout(io.StringIO()):
            out = factcheck.fact_check_v1(data(), gem, cfg={"fact_check_strict": False})
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")
        self.assertEqual(out["title"], "عنوان")

    def test_gemini_error_is_skipped_after_retries(self):
        calls = []
        def boom(p):
            calls.append(1)
            raise RuntimeError("gemini down")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check_v1(data(), boom, cfg={})
        self.assertEqual(len(calls), 3)
        self.assertIn("FACTCHECK SKIPPED", buf.getvalue())
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")

    def test_quota_stop_keeps_the_unchecked_text(self):
        def boom(p):
            raise QuotaStop("quota")
        with contextlib.redirect_stdout(io.StringIO()):
            out = factcheck.fact_check_v1(data(), boom, cfg={})
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")
        self.assertIn("fact_check_skipped", out)

    def test_disabled_in_config(self):
        called = []
        out = factcheck.fact_check_v1(data(), lambda p: called.append(1), cfg={"fact_check": False})
        self.assertEqual(called, [])
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")


class ShrinkAttributionTests(unittest.TestCase):
    """النقص اللي سببه إسقاط مشهد مايتنسبش للتدقيق."""

    def _scenes(self, n=4, words=12):
        return [{"narration": " ".join(["كلمة"] * words)} for _ in range(n)]

    def test_a_guard_drop_is_named_as_such(self):
        scenes = self._scenes()
        before = 48
        del scenes[2]                     # مشهد واحد اتشال: 12 كلمة من 48 = 25%
        d = {"scenes": scenes, "religious_dropped": [3]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            factcheck.shrink_guard(d, before, cfg={})
        out = buf.getvalue()
        self.assertIn("1 scene(s) dropped by the religious guard", out)
        self.assertIn("no scene text changed", out)
        self.assertNotIn("text shrank", out)

    def test_a_real_shrink_is_still_reported_as_a_shrink(self):
        d = {"scenes": self._scenes()}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            factcheck.shrink_guard(d, 60, cfg={})       # 48 من 60 = نقص 20%
        self.assertIn("text shrank", buf.getvalue())


class ShrinkGuardTests(unittest.TestCase):
    """التدقيق شغله يشيل تفاصيل، فالنقص شوية طبيعي: النسبة هي اللي تحكم."""

    def _data(self, words_each=10, n=3):
        return {"scenes": [{"narration": " ".join(["كلمة"] * words_each)}
                           for _ in range(n)]}

    def test_small_shrink_passes_and_is_recorded(self):
        d = self._data()
        after = {"scenes": [{"narration": " ".join(["كلمة"] * 9)} for _ in range(3)]}
        out = factcheck.shrink_guard(after, factcheck._words(d), cfg={})
        self.assertAlmostEqual(out["fact_check_shrink"], 0.1, places=2)

    def test_big_shrink_fails(self):
        d = self._data()
        after = {"scenes": [{"narration": " ".join(["كلمة"] * 5)} for _ in range(3)]}
        with self.assertRaises(PermanentError) as ctx:
            factcheck.shrink_guard(after, factcheck._words(d), cfg={})
        self.assertIn("50%", str(ctx.exception))

    def test_limit_is_configurable(self):
        d = self._data()
        after = {"scenes": [{"narration": " ".join(["كلمة"] * 8)} for _ in range(3)]}
        self.assertTrue(factcheck.shrink_guard(after, factcheck._words(d),
                                               cfg={"fact_check_max_shrink": 0.3}))
        with self.assertRaises(PermanentError):
            factcheck.shrink_guard(after, factcheck._words(d),
                                   cfg={"fact_check_max_shrink": 0.1})

    def test_empty_scene_fails_even_with_a_generous_limit(self):
        after = {"scenes": [{"narration": "كلمة"}, {"narration": ""}]}
        with self.assertRaises(PermanentError):
            factcheck.shrink_guard(after, 20, cfg={"fact_check_max_shrink": 0.99})

    def test_lenient_mode_tolerates_the_shrink(self):
        d = self._data()
        after = {"scenes": [{"narration": "كلمة"}] * 3}
        out = factcheck.shrink_guard(after, factcheck._words(d),
                                     cfg={"fact_check_strict": False})
        self.assertAlmostEqual(out["fact_check_shrink"], 0.9, places=2)

    def test_an_emptied_script_fails_even_in_lenient_mode(self):
        d = self._data()
        after = {"scenes": [{"narration": " "} for _ in range(3)]}
        with self.assertRaises(PermanentError):
            factcheck.shrink_guard(after, factcheck._words(d),
                                   cfg={"fact_check_strict": False})

    def test_no_change_is_zero(self):
        d = self._data()
        out = factcheck.shrink_guard(d, factcheck._words(d), cfg={})
        self.assertEqual(out["fact_check_shrink"], 0.0)


class FactCheck2Tests(unittest.TestCase):
    def test_flagged_removals_that_shrink_too_much_stop_the_build(self):
        # المشاهد اللي فيها إزالة معلنة بتاخد النص الجديد، والنقص الكبير بيوقف البناء
        def gem(p):
            return {"scenes": [{"narration": "أ"}, {"narration": "ب"}],
                    "claims": [{"claim": "معلومة", "confidence": "low",
                                "action": "removed", "scene": 0},
                               {"claim": "معلومة تانية", "confidence": "low",
                                "action": "removed", "scene": 1}]}
        with self.assertRaises(PermanentError):
            factcheck.fact_check(data(), gem, cfg={"wiki_check": False})

    def test_unflagged_shrink_keeps_the_original_text(self):
        # مفيش إزالة معلنة = إعادة صياغة أقصر، بنرجّع النص الأصلي
        def gem(p):
            return {"scenes": [{"narration": "أ"}, {"narration": "ب"}]}
        out = factcheck.fact_check(data(), gem, cfg={"wiki_check": False})
        self.assertEqual([x["narration"] for x in out["scenes"]],
                         ["مشهد أول عن الأهرامات", "مشهد تاني عن الأهرامات"])
        self.assertEqual(out["fact_check_shrink"], 0.0)


class KeepRemovedOnlyTests(unittest.TestCase):
    """التدقيق بيغيّر مشهد بس لما يشيل منه حاجة فعلًا، مش لما يعيد صياغته."""

    def _data(self):
        return {"topic": "الأهرامات (Egyptian pyramids)", "title": "عنوان",
                "description": "وصف",
                "scenes": [{"narration": " ".join(["كلمة"] * 10)},
                           {"narration": " ".join(["سطر"] * 10)}]}

    def _gem(self, v2_scenes, claims):
        def gem(p):
            if "مدقق حقائق صارم" in p:
                return {"scenes": json.loads(json.dumps(self._data()["scenes"])),
                        "changes": []}
            if "مراجع حقائق متشكك" in p:
                return {"scenes": v2_scenes, "claims": claims}
            return {}
        return gem

    def _run(self, v2_scenes, claims):
        d = self._data()
        orig = [x["narration"] for x in d["scenes"]]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check(d, self._gem(v2_scenes, claims),
                                       cfg={"wiki_check": False})
        return out, orig, buf.getvalue()

    def test_scene_with_no_claims_is_kept_verbatim(self):
        out, orig, _ = self._run([{"narration": " ".join(["كلمة"] * 5)},
                                  {"narration": " ".join(["سطر"] * 5)}], [])
        self.assertEqual([x["narration"] for x in out["scenes"]], orig)
        self.assertEqual(out["fact_check_shrink"], 0.0)

    def test_scene_with_a_removed_claim_takes_the_rewrite(self):
        short = " ".join(["كلمة"] * 7)
        out, orig, _ = self._run(
            [{"narration": short}, {"narration": " ".join(["سطر"] * 4)}],
            [{"claim": "معلومة مش مؤكدة", "confidence": "low",
              "action": "removed", "scene": 0}])
        self.assertEqual(out["scenes"][0]["narration"], short)
        self.assertEqual(out["scenes"][1]["narration"], orig[1])

    def test_longer_rewrite_with_no_claims_is_kept_as_written(self):
        out, orig, _ = self._run([{"narration": " ".join(["كلمة"] * 20)},
                                  {"narration": " ".join(["سطر"] * 20)}], [])
        self.assertEqual([x["narration"] for x in out["scenes"]], orig)

    def test_softened_claim_with_a_small_cut_keeps_the_rewrite(self):
        # تعميم معلومة (softened) تعديل حقيقي، والنص الجديد بيكمل طول ما القص
        # في حدود 10% - 10 كلمات لـ9 = 10%.
        short = " ".join(["كلمة"] * 9)
        out, _, _ = self._run(
            [{"narration": short}, {"narration": " ".join(["سطر"] * 4)}],
            [{"claim": "رقم غير مؤكد", "confidence": "medium",
              "action": "softened", "scene": 0}])
        self.assertEqual(out["scenes"][0]["narration"], short)

    def test_softened_claim_with_a_big_cut_keeps_the_original(self):
        # نفس الادعاء المتلطّف، بس المشهد اتقص 20% من غير ما يتشال منه حاجة:
        # ده ضغط أسلوبي مش تدقيق، فالنص الأصلي هو اللي يفضل (تشغيل 94).
        short = " ".join(["كلمة"] * 8)
        out, orig, text = self._run(
            [{"narration": short}, {"narration": " ".join(["سطر"] * 4)}],
            [{"claim": "رقم غير مؤكد", "confidence": "medium",
              "action": "softened", "scene": 0}])
        self.assertEqual(out["scenes"][0]["narration"], orig[0])
        self.assertIn("rewrite rejected", text)

    def test_reworded_change_is_kept_as_written(self):
        # kind=reworded معناه صياغة بس، فالنص الأصلي هو اللي يفضل
        d = self._data()
        orig = [x["narration"] for x in d["scenes"]]

        def gem(p):
            if "مدقق حقائق صارم" in p:
                return {"scenes": [{"narration": " ".join(["كلمة"] * 4)},
                                   {"narration": " ".join(["سطر"] * 10)}],
                        "changes": [{"scene": 0, "note": "إعادة صياغة",
                                     "kind": "reworded"}]}
            if "مراجع حقائق متشكك" in p:
                return {"scenes": [{"narration": " ".join(["كلمة"] * 4)},
                                   {"narration": " ".join(["سطر"] * 10)}], "claims": []}
            return {}

        with contextlib.redirect_stdout(io.StringIO()):
            out = factcheck.fact_check(d, gem, cfg={"wiki_check": False})
        self.assertEqual([x["narration"] for x in out["scenes"]], orig)

    def test_log_lines_report_both_cases(self):
        _, _, text = self._run(
            [{"narration": " ".join(["كلمة"] * 7)}, {"narration": " ".join(["سطر"] * 4)}],
            [{"claim": "معلومة مش مؤكدة", "confidence": "low",
              "action": "removed", "scene": 0}])
        self.assertIn("FACTCHECK scene 1: rewritten, shorter by 3 words, 1 claim removed", text)
        self.assertIn("FACTCHECK scene 2: kept as written", text)

    def test_totals_still_add_up(self):
        out, _, text = self._run(
            [{"narration": " ".join(["كلمة"] * 7)}, {"narration": " ".join(["سطر"] * 10)}],
            [{"claim": "معلومة مش مؤكدة", "confidence": "low",
              "action": "removed", "scene": 0}])
        self.assertAlmostEqual(out["fact_check_shrink"], 0.15, places=2)
        self.assertIn("Fact-check: text shrank 15% (20 -> 17 words)", text)

    def test_sources_are_recorded_from_wikipedia(self):
        class Http:
            def get(self, url, **k):
                class R:
                    def raise_for_status(self): pass
                    def json(self):
                        return {"query": {"pages": {"1": {
                            "index": 1, "title": "أهرامات الجيزة",
                            "fullurl": "https://ar.wikipedia.org/wiki/x",
                            "extract": "ن" * 300}}}}
                return R()

        def gem(p):
            return {"scenes": [{"narration": "مشهد أول عن الأهرامات"},
                               {"narration": "مشهد تاني عن الأهرامات"}],
                    "claims": [{"claim": "c", "confidence": "low", "action": "removed"}]}
        out = factcheck.fact_check2(data(), gem, cfg={"wiki_check": True}, http=Http())
        self.assertTrue(out["sources"])
        self.assertEqual(out["sources"][0]["title"], "أهرامات الجيزة")

    def test_full_chain_runs_both_steps(self):
        calls = []
        def gem(p):
            calls.append(p[:20])
            return {"scenes": [{"narration": "مشهد أول عن الأهرامات"},
                               {"narration": "مشهد تاني عن الأهرامات"}]}
        factcheck.fact_check(data(), gem, cfg={"wiki_check": False})
        self.assertEqual(len(calls), 2, "v1 then v2")


class ReviewChainTests(unittest.TestCase):
    """سلسلة المراجعة: المزوّد الأول، وبعده Cloudflare، وبعده Groq.

    كل مزوّد بيتنادى بس لو اللي قبله مارجّعش تدقيق حقيقي، وكل واحد بياخد سطر
    verdict في اللوج، وآخر سطر بيقول مين اللي رد أو إن مفيش حد رد.
    """

    def _data(self):
        return {"topic": "قصة", "title": "عنوان", "description": "وصف",
                "scenes": [{"narration": " ".join(["كلمة"] * 16)} for _ in range(20)]}

    def _primary(self, d, claims_n=1):
        scenes = [{"narration": x["narration"]} for x in d["scenes"]]

        def gem(p):
            if "مدقق حقائق صارم" in p:
                return {"scenes": scenes, "changes": []}
            if "مراجع حقائق متشكك" in p:
                return {"scenes": scenes,
                        "claims": [{"claim": "c%d" % i, "confidence": "high",
                                    "action": "kept", "scene": 0}
                                   for i in range(claims_n)]}
            return {}
        return gem

    def _provider(self, d, claims_n=12):
        scenes = [{"narration": x["narration"]} for x in d["scenes"]]
        calls = []

        def fn(prompt, cfg=None, log=print):
            calls.append(1)
            if claims_n is None:
                return None
            return {"scenes": scenes,
                    "claims": [{"claim": "b%d" % i, "confidence": "high",
                                "action": "kept", "scene": i % len(scenes)}
                               for i in range(claims_n)]}
        fn.calls = calls
        return fn

    def _run(self, d, primary, chain, cfg=None):
        buf = io.StringIO()
        with mock.patch.object(factcheck, "_review_backups", lambda cfg=None: chain):
            with contextlib.redirect_stdout(buf):
                out = factcheck.fact_check(d, primary,
                                           cfg=cfg or {"wiki_check": False})
        return out, buf.getvalue()

    def test_a_degenerate_primary_walks_the_chain_until_one_answers(self):
        d = self._data()
        cf = self._provider(d, claims_n=1)
        gq = self._provider(d, claims_n=12)
        out, text = self._run(d, self._primary(d, claims_n=1),
                              [("cloudflare", cf), ("groq", gq)])
        self.assertEqual(len(cf.calls), 1, "cloudflare لازم يتسأل مرة")
        self.assertEqual(len(gq.calls), 1, "groq لازم يتسأل بعد ما cloudflare فشل")
        self.assertNotIn("fact_check_skipped", out)
        self.assertIn("answered by groq", text)
        self.assertIn("cloudflare reply is not a real audit", text)
        self.assertIn("chain stops here", text)

    def test_a_real_primary_review_never_touches_the_chain(self):
        d = self._data()
        cf = self._provider(d)
        gq = self._provider(d)
        out, text = self._run(d, self._primary(d, claims_n=12),
                              [("cloudflare", cf), ("groq", gq)])
        self.assertEqual(cf.calls, [])
        self.assertEqual(gq.calls, [])
        self.assertNotIn("fact_check_skipped", out)

    def test_when_every_provider_is_degenerate_the_audit_is_unchecked(self):
        d = self._data()
        cf = self._provider(d, claims_n=1)
        gq = self._provider(d, claims_n=1)
        out, text = self._run(d, self._primary(d, claims_n=1),
                              [("cloudflare", cf), ("groq", gq)])
        self.assertIn("fact_check_skipped", out)
        self.assertIn("no provider returned a usable audit", text)
        self.assertIn("cloudflare", text)
        self.assertIn("groq", text)
        self.assertEqual(len(cf.calls), 1)
        self.assertEqual(len(gq.calls), 1)

    def test_a_provider_that_raises_does_not_stop_the_chain(self):
        d = self._data()
        gq = self._provider(d, claims_n=12)

        def boom(prompt, cfg=None, log=print):
            raise RuntimeError("cloudflare down")
        out, text = self._run(d, self._primary(d, claims_n=1),
                              [("cloudflare", boom), ("groq", gq)])
        self.assertIn("cloudflare failed", text)
        self.assertIn("answered by groq", text)
        self.assertNotIn("fact_check_skipped", out)

    def test_no_backup_configured_keeps_the_old_behaviour(self):
        d = self._data()
        out, text = self._run(d, self._primary(d, claims_n=1), [])
        self.assertIn("fact_check_skipped", out)
        self.assertIn("no provider returned a usable audit", text)


class ReviewJsonTests(unittest.TestCase):
    """رد المراجعة اللي حواليه كلام أو سياج مش رد فاشل - بنقطعه ونقراه."""

    def test_json_surrounded_by_prose_is_still_read(self):
        from autovideo.script import providers
        txt = 'طبعًا، ده التدقيق:\n{"scenes": [{"narration": "نص"}], "claims": []}\nأتمنى يكون مفيد.'
        data = providers._json_from_text(txt)
        self.assertEqual(data["scenes"][0]["narration"], "نص")

    def test_json_inside_a_code_fence_with_chatter_is_still_read(self):
        from autovideo.script import providers
        txt = 'Here you go:\n```json\n{"claims": [{"claim": "x"}]}\n```\nDone.'
        data = providers._json_from_text(txt)
        self.assertEqual(len(data["claims"]), 1)

    def test_a_reply_with_no_json_at_all_still_raises(self):
        from autovideo.script import providers
        with self.assertRaises(ValueError):
            providers._json_from_text("مفيش JSON هنا خالص")

    def test_braces_inside_strings_do_not_confuse_the_span(self):
        from autovideo.script import providers
        txt = 'x {"a": "قوس } جوه نص", "b": {"c": 1}} y'
        data = providers._json_from_text(txt)
        self.assertEqual(data["a"], "قوس } جوه نص")
        self.assertEqual(data["b"]["c"], 1)



class ReviewBackupChainTests(unittest.TestCase):
    """ترتيب السلسلة: Gemini بموديل أكبر، وبعده Cloudflare، وبعده Groq."""

    def test_the_chain_order(self):
        from autovideo.script import providers
        names = [n for n, _ in providers.review_backups()]
        self.assertEqual(names, ["gemini-flash", "cloudflare", "groq"])

    def test_gemini_review_without_a_key_returns_none_and_says_why(self):
        from autovideo.script import providers
        lines = []
        got = providers.gemini_review("prompt", cfg={"gemini_key": ""},
                                      log=lines.append)
        self.assertIsNone(got)
        self.assertTrue(any("gemini" in str(x) for x in lines),
                        "لازم يبان في اللوج إن Gemini مارجّعش حاجة")



class ReviewSchemaTests(unittest.TestCase):
    """مخطط رد المراجعة: الشكل ملزم، والحد الأدنى بيتحول لـminItems."""

    def test_without_a_floor_the_claims_array_has_no_minimum(self):
        from autovideo.script import providers
        schema = providers._review_schema(0)
        self.assertNotIn("minItems", schema["properties"]["claims"])

    def test_the_floor_becomes_min_items(self):
        from autovideo.script import providers
        schema = providers._review_schema(9)
        self.assertEqual(schema["properties"]["claims"]["minItems"], 9)

    def test_the_schema_forbids_a_claim_without_its_fields(self):
        from autovideo.script import providers
        claim = providers.REVIEW_SCHEMA["properties"]["claims"]["items"]
        self.assertEqual(sorted(claim["required"]),
                         ["action", "claim", "confidence", "scene"])

    def test_a_schema_constrained_reply_is_parsed(self):
        from autovideo.script import providers

        class FakeResponse:
            status_code = 200
            text = ""

            def json(self):
                return {"candidates": [{"content": {"parts": [{"text":
                        '{"scenes": [{"narration": "نص"}], "claims": '
                        '[{"claim": "س", "confidence": "high", '
                        '"action": "kept", "scene": 0}]}'}]}}]}

        class FakeHttp:
            def post(self, url, headers=None, json=None, timeout=None):
                FakeHttp.url = url
                FakeHttp.body = json
                return FakeResponse()

        got = providers.gemini_review("prompt", cfg={"gemini_key": "k",
                                                     "review_floor": 9},
                                      http=FakeHttp(), log=lambda *a, **k: None)
        self.assertEqual(got["claims"][0]["claim"], "س")
        self.assertIn("responseSchema", FakeHttp.body["generationConfig"])
        self.assertEqual(
            FakeHttp.body["generationConfig"]["responseSchema"]
            ["properties"]["claims"]["minItems"], 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)

class SkipTests(unittest.TestCase):
    """المدقق اللي بيرجع شكل غلط مايوقفش النشر، بس لازم يبان إن الفيديو ماتدققش."""

    def test_the_religious_guard_still_runs_after_a_skip(self):
        called = []

        def gem(p):
            return {"scenes": []}          # شكل غلط في كل المحاولات

        def fake_guard(data, gemini_fn, cfg=None, log=print):
            called.append(1)
            return data

        with contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(factcheck.religious, "check_and_fix", fake_guard):
                factcheck.fact_check(data(), gem, cfg={"wiki_check": False})
        self.assertEqual(called, [1], "الحارس الشرعي بيفضل شغال بعد التخطي")

    def test_both_passes_skipping_keeps_the_text(self):
        def gem(p):
            return {"nope": 1}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check(data(), gem, cfg={"wiki_check": False})
        text = buf.getvalue()
        self.assertIn("FACTCHECK SKIPPED", text)
        self.assertIn("Fact-check: UNCHECKED", text)
        self.assertEqual([x["narration"] for x in out["scenes"]],
                         ["مشهد أول عن الأهرامات", "مشهد تاني عن الأهرامات"])
        self.assertIn("fact_check_skipped", out)

    def test_wrong_claims_shape_is_retried_then_treated_as_empty(self):
        v2_calls = []

        def gem(p):
            if "مدقق حقائق صارم" in p:
                return {"scenes": [{"narration": "مشهد أول عن الأهرامات"},
                                   {"narration": "مشهد تاني عن الأهرامات"}]}
            v2_calls.append(1)
            return {"scenes": [{"narration": "مشهد أول عن الأهرامات"},
                               {"narration": "مشهد تاني عن الأهرامات"}],
                    "claims": "مش قايمة"}

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check2(data(), gem, cfg={"wiki_check": False})
        text = buf.getvalue()
        self.assertEqual(len(v2_calls), 3, "محاولة + إعادتين")
        self.assertIn("claims is str, not a list - retrying", text)
        self.assertIn("treating as no claims", text)
        self.assertEqual([x["narration"] for x in out["scenes"]],
                         ["مشهد أول عن الأهرامات", "مشهد تاني عن الأهرامات"])
        self.assertNotIn("fact_check_skipped", out)
