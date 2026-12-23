#!/usr/bin/env python3
"""script/factcheck.py: الشكل المطلوب، ورفض الردود الغلط، وتسجيل المراجع."""
import unittest

import helpers  # noqa: F401

from autovideo.errors import PermanentError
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

    def test_wrong_length_stops_the_build(self):
        # التدقيق اللي بيرجع شكل غلط = مفيش تدقيق، والبناء يقف
        def gem(p):
            return {"scenes": [{"narration": "أ"}], "title": "س"}
        with self.assertRaises(PermanentError):
            factcheck.fact_check_v1(data(), gem, cfg={})

    def test_wrong_length_is_tolerated_when_not_strict(self):
        def gem(p):
            return {"scenes": [{"narration": "أ"}], "title": "س"}
        out = factcheck.fact_check_v1(data(), gem, cfg={"fact_check_strict": False})
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")
        self.assertEqual(out["title"], "عنوان")

    def test_gemini_error_stops_the_build(self):
        def boom(p):
            raise RuntimeError("gemini down")
        with self.assertRaises(PermanentError):
            factcheck.fact_check_v1(data(), boom, cfg={})

    def test_disabled_in_config(self):
        called = []
        out = factcheck.fact_check_v1(data(), lambda p: called.append(1), cfg={"fact_check": False})
        self.assertEqual(called, [])
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")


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
    def test_shrunk_text_stops_the_build(self):
        def gem(p):
            return {"scenes": [{"narration": "أ"}, {"narration": "ب"}]}
        with self.assertRaises(PermanentError):
            factcheck.fact_check(data(), gem, cfg={"wiki_check": False})

    def test_shrunk_text_is_tolerated_when_not_strict(self):
        def gem(p):
            return {"scenes": [{"narration": "أ"}, {"narration": "ب"}]}
        out = factcheck.fact_check(data(), gem,
                                   cfg={"wiki_check": False, "fact_check_strict": False})
        self.assertEqual(out["scenes"][0]["narration"], "أ")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
