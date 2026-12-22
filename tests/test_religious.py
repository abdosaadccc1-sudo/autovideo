#!/usr/bin/env python3
"""script/religious.py: حارس الدقة الشرعية."""
import json
import unittest

import helpers  # noqa: F401

from autovideo.script import religious, writer

SCRIPT = {"title": "قصة", "description": "وصف",
          "scenes": [{"narration": "قال رسول الله ﷺ: من قال لا إله إلا الله دخل الجنة."},
                     {"narration": "وفي الحديث: الصبر نصف الإيمان."},
                     {"narration": "قال الله تعالى في سورة البقرة آية 153 إن الله مع الصابرين."}]}


def scene(text):
    return {"scenes": [{"narration": text}]}


class RulesTests(unittest.TestCase):
    def test_rules_are_on_by_default(self):
        self.assertTrue(religious.enabled({}))
        self.assertIn("لا تختلق حديثا", religious.prompt_block({}))

    def test_rules_can_be_switched_off(self):
        cfg = {"religious_guard": False}
        self.assertFalse(religious.enabled(cfg))
        self.assertEqual(religious.prompt_block(cfg), "")

    def test_writer_prompt_carries_the_rules(self):
        p = writer.script_prompt("head", "topic", 3, 50, "قصة", religious.prompt_block({}))
        self.assertIn("لا تفتِ", p)
        self.assertIn("اذكر مصدره", p)

    def test_writer_prompt_without_the_guard(self):
        p = writer.script_prompt("head", "topic", 3, 50, "قصة", religious.prompt_block({"religious_guard": False}))
        self.assertNotIn("لا تفتِ", p)


class ViolationTests(unittest.TestCase):
    def test_unknown_hadith_without_source_is_flagged(self):
        v = religious.violations(scene("قال رسول الله ﷺ: من صلى الفجر فهو في ذمة الله."))
        self.assertEqual(v[0]["kind"], "hadith")
        self.assertEqual(v[0]["scene"], 0)

    def test_hadith_with_a_named_source_passes(self):
        self.assertEqual(religious.violations(
            scene("قال رسول الله ﷺ: إنما الأعمال بالنيات، رواه البخاري.")), [])

    def test_ayah_with_surah_and_number_passes(self):
        self.assertEqual(religious.violations(
            scene("قال الله تعالى في سورة البقرة آية 153 إن الله مع الصابرين.")), [])

    def test_fatwa_phrasing_is_flagged(self):
        v = religious.violations(scene("وهذا يجوز في كل الحالات بلا خلاف."))
        self.assertEqual(v[0]["kind"], "ruling")

    def test_plain_narration_is_clean(self):
        self.assertEqual(religious.violations(
            scene("وُلد النبي ﷺ في مكة عام الفيل ونشأ فيها.")), [])

    def test_title_and_description_are_checked_too(self):
        d = {"title": "قال رسول الله ﷺ: كلام بلا مصدر", "description": "وصف",
             "scenes": [{"narration": "مشهد عادي"}]}
        v = religious.violations(d)
        self.assertEqual(v[0]["field"], "title")


class FixTests(unittest.TestCase):
    def test_disabled_guard_changes_nothing(self):
        d = json.loads(json.dumps(SCRIPT))
        out = religious.check_and_fix(d, lambda p: {"scenes": []},
                                      {"religious_guard": False}, log=lambda m: None)
        self.assertEqual(out["scenes"][0]["narration"], SCRIPT["scenes"][0]["narration"])

    def test_clean_script_is_left_alone(self):
        d = scene("قال رسول الله ﷺ: إنما الأعمال بالنيات، رواه البخاري.")
        called = []
        religious.check_and_fix(d, lambda p: called.append(p) or {}, {}, log=lambda m: None)
        self.assertEqual(called, [])

    def test_model_correction_is_applied(self):
        d = json.loads(json.dumps(SCRIPT))

        def fake(prompt):
            self.assertIn("لا تختلق حديثا", prompt)
            return {"scenes": [
                {"narration": "من قال لا إله إلا الله دخل الجنة، رواه البخاري."},
                {"narration": "الصبر نصف الإيمان، متفق عليه."},
                {"narration": "قال الله تعالى في سورة البقرة آية 153 إن الله مع الصابرين."}]}
        out = religious.check_and_fix(d, fake, {}, log=lambda m: None)
        self.assertEqual(religious.violations(out), [])
        self.assertIn("رواه البخاري", out["scenes"][0]["narration"])

    def test_uncorrected_hadith_is_removed_not_kept(self):
        d = json.loads(json.dumps(SCRIPT))
        out = religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertNotIn("قال رسول الله", out["scenes"][0]["narration"])
        self.assertEqual(religious.violations(out), [])
        # المشهد التاني برضه اتصلّح، والآية اللي بمصدر فضلت
        self.assertNotIn("وفي الحديث", out["scenes"][1]["narration"])
        self.assertIn("سورة البقرة", out["scenes"][2]["narration"])

    def test_model_returning_wrong_shape_falls_back_to_removal(self):
        d = json.loads(json.dumps(SCRIPT))
        out = religious.check_and_fix(d, lambda p: {"scenes": [{"narration": "x"}]}, {},
                                      log=lambda m: None)
        self.assertEqual(religious.violations(out), [])

    def test_model_error_falls_back_to_removal(self):
        d = json.loads(json.dumps(SCRIPT))

        def boom(prompt):
            raise RuntimeError("gemini down")
        out = religious.check_and_fix(d, boom, {}, log=lambda m: None)
        self.assertEqual(religious.violations(out), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
