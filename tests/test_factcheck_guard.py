"""اختبار حارس التدقيق: مشهد بيتقص من غير ما يتشال منه ادعاء بيرجع لأصله،
والرد اللي فيه ادعاءات أقل من الحد مايتحسبش توثيق.

الأرقام هنا من تشغيل #94 الحقيقي: 21 مشهد، 340 كلمة، 18 مشهد اتعادت كتابته،
134 كلمة اتحذفت (46% - البناء وقف)، منها 63 كلمة في 7 مشاهد اتشال منها ادعاء.
"""
import json
import unittest
from unittest import mock

from autovideo.script import factcheck

CFG = {"fact_check_strict": True, "fact_check_retries": 0, "wiki_check": False}

# (رقم المشهد من 0، كلمات اتقصّت، نوع التعديل) - من لوج التشغيل 94 بالحرف
RUN94 = [
    (1, 8, "softened"), (2, 10, "removed"), (3, 8, "softened"),
    (4, 8, "removed"), (5, 7, "softened"), (6, 9, "softened"),
    (7, 3, "removed"), (8, 9, "removed"), (9, 9, "softened"),
    (11, 2, "softened"), (12, 7, "softened"), (13, 14, "removed"),
    (14, 11, "removed"), (15, 6, "softened"), (16, 5, "softened"),
    (17, 8, "removed"), (18, 5, "softened"), (19, 5, "softened"),
]


def _scene(words, tag):
    return " ".join(["%s%d" % (tag, i) for i in range(words)])


def _run94_data():
    """نص أصلي 340 كلمة (20 مشهد × 16 + آخر مشهد 20) ونسخة #94 المقصوصة."""
    orig = [_scene(16, "a") for _ in range(20)] + [_scene(20, "a")]
    assert sum(len(t.split()) for t in orig) == 340
    new = list(orig)
    claims = []
    for idx, cut, action in RUN94:
        words = orig[idx].split()
        new[idx] = " ".join(words[:len(words) - cut])
        claims.append({"claim": "c%d" % idx, "confidence": "low" if action == "removed"
                       else "medium", "action": action, "scene": idx})
    data = {"scenes": [{"narration": t} for t in new], "topic": "قصة"}
    return data, orig, claims


def _stats(claims, orig):
    st = {"by_scene": {}, "unattributed": 0}
    factcheck._collect_edits(st, claims, orig)
    return st


class KeepEditedOnlyTest(unittest.TestCase):
    def test_scenes_that_only_softened_a_claim_keep_their_original_text(self):
        data, orig, claims = _run94_data()
        data = factcheck.keep_edited_only(data, orig, _stats(claims, orig), CFG,
                                          log=lambda *a, **k: None)
        for idx, cut, action in RUN94:
            got = data["scenes"][idx]["narration"]
            if action == "removed":
                self.assertNotEqual(got, orig[idx], "scene %d: removal should stay" % idx)
            else:
                self.assertEqual(got, orig[idx],
                                 "scene %d: no claim removed, keep the original" % idx)

    def test_run94_would_shrink_19_percent_instead_of_46(self):
        data, orig, claims = _run94_data()
        data = factcheck.keep_edited_only(data, orig, _stats(claims, orig), CFG,
                                          log=lambda *a, **k: None)
        after = sum(len(s["narration"].split()) for s in data["scenes"])
        self.assertEqual(after, 277)          # 340 - 63 (مشاهد الادعاءات المشالة)
        self.assertAlmostEqual(1 - after / 340.0, 0.185, places=3)
        # تحت الحد: البناء بيكمل
        out = factcheck.shrink_guard(data, 340, CFG)
        self.assertAlmostEqual(out["fact_check_shrink"], 0.185, places=3)

    def test_the_old_behaviour_is_still_caught_by_the_cap(self):
        # اللي حصل فعلًا في #94: كل النص المقصوص اتقبل → 46%
        with self.assertRaises(factcheck.PermanentError) as ctx:
            factcheck.shrink_guard({"scenes": [{"narration": "كلمة " * 182}]}, 340, CFG)
        self.assertIn("46%", str(ctx.exception))

    def test_a_scene_cut_within_ten_percent_is_accepted(self):
        orig = ["كلمة " * 20]
        data = {"scenes": [{"narration": "كلمة " * 18}]}   # -10% بالظبط
        claims = [{"claim": "x", "action": "softened", "scene": 0}]
        out = factcheck.keep_edited_only(data, orig, _stats(claims, orig), CFG,
                                         log=lambda *a, **k: None)
        self.assertEqual(len(out["scenes"][0]["narration"].split()), 18)


class ClaimsFloorTest(unittest.TestCase):
    def test_the_floor_scales_with_the_words(self):
        self.assertEqual(factcheck._claims_floor({}, 324), 10)   # 3 لكل 100 كلمة
        self.assertEqual(factcheck._claims_floor({}, 340), 10)
        self.assertEqual(factcheck._claims_floor({}, 10), 1)
        self.assertEqual(factcheck._claims_floor({"fact_check_min_claims_per_100": 0}, 324), 0)

    def test_a_pass_through_response_is_not_verification(self):
        # رد #92: ادعاء واحد على نص 324 كلمة، ومفيش أي تغيير
        orig = [_scene(16, "b") for _ in range(20)] + [_scene(4, "b")]
        data = {"scenes": [{"narration": t} for t in orig], "topic": "قصة"}
        reply = json.dumps({"scenes": [{"narration": t} for t in orig],
                            "claims": [{"claim": "x", "confidence": "high",
                                        "action": "kept", "scene": 0}]},
                           ensure_ascii=False)
        out = factcheck.fact_check2(data, lambda prompt: json.loads(reply), CFG,
                                    http=mock.Mock(), stats=None, orig=orig)
        self.assertIn("fact_check_skipped", out)
        self.assertIn("floor", out["fact_check_skipped"])
        # والنص ما اتغيّرش
        self.assertEqual([s["narration"] for s in out["scenes"]], orig)

    def test_a_real_audit_passes_the_floor(self):
        orig = [_scene(16, "b") for _ in range(20)] + [_scene(4, "b")]
        data = {"scenes": [{"narration": t} for t in orig], "topic": "قصة"}
        claims = [{"claim": "c%d" % i, "confidence": "high", "action": "kept",
                   "scene": i % 21} for i in range(12)]
        reply = json.dumps({"scenes": [{"narration": t} for t in orig],
                            "claims": claims}, ensure_ascii=False)
        out = factcheck.fact_check2(data, lambda prompt: json.loads(reply), CFG,
                                    http=mock.Mock(), stats=None, orig=orig)
        self.assertNotIn("fact_check_skipped", out)


if __name__ == "__main__":
    unittest.main()
