#!/usr/bin/env python3
"""script/religious.py: حارس الدقة الشرعية."""
import json
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import errors
from autovideo.errors import PermanentError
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


class CitationStructureTests(unittest.TestCase):
    """الكشف بالبنية: الكلمة العادية مش مصدر، وصيغة النقل هي اللي بتفرق."""

    def kind(self, text):
        v = religious.violations(scene(text))
        return v[0]["kind"] if v else None

    # أخطاء الحارس القديم (كانت بتعدي أو ما كانتش بتتكشف)
    def test_ordinary_word_muslim_is_not_a_source(self):
        self.assertEqual(self.kind("قال رسول الله: المسلم أخو المسلم."), "hadith")

    def test_ordinary_word_sahih_is_not_a_source(self):
        self.assertEqual(self.kind("قال النبي: صحيح أن الصبر خير."), "hadith")

    def test_ordinary_word_ahmad_is_not_a_source(self):
        self.assertEqual(self.kind("قال رسول الله: أحمد الله على نعمه."), "hadith")

    def test_nabi_quote_without_a_colon_is_caught(self):
        self.assertEqual(self.kind("قال النبي إن الصلاة عماد الدين."), "hadith")

    def test_prophetic_practice_statement_needs_a_source(self):
        self.assertEqual(self.kind("كان النبي ﷺ يصلي بالليل إحدى عشرة ركعة."), "hadith")

    def test_hadith_phrase_without_source_is_caught(self):
        self.assertEqual(self.kind("وفي الحديث: الصبر نصف الإيمان."), "hadith")

    def test_verse_without_surah_is_caught(self):
        self.assertEqual(self.kind("قال تعالى إن الله مع الصابرين."), "verse")

    def test_verse_with_surah_but_no_number_is_caught(self):
        self.assertEqual(self.kind("قال تعالى في سورة البقرة إن الله مع الصابرين."), "verse")

    # ماينفعش نغلط في النص العادي (false positives)
    def test_plain_sentence_with_the_word_muslim_is_clean(self):
        self.assertIsNone(self.kind("المسلم أخو المسلم في الحق."))

    def test_birth_statement_is_clean(self):
        self.assertIsNone(self.kind("وُلد النبي ﷺ في مكة عام الفيل ونشأ فيها."))

    def test_ordinary_name_is_clean(self):
        self.assertIsNone(self.kind("أحمد شوقي شاعر مصري كبير."))

    def test_fact_about_a_surah_is_clean(self):
        self.assertIsNone(self.kind("سورة البقرة أطول سورة في القرآن."))

    def test_a_hadith_cited_to_the_wrong_collection_is_dropped(self):
        self.assertEqual(
            self.kind("قال النبي: الطهور شطر الإيمان، سنن الترمذي."),
            "hadith_unverified")

    def test_hadith_with_a_real_citation_passes(self):
        for text in ("قال رسول الله ﷺ: إنما الأعمال بالنيات، رواه البخاري.",
                     "قال النبي: الدين النصيحة، رواه مسلم.",
                     "قال رسول الله ﷺ: من غشنا فليس منا، متفق عليه.",
                     # «الطهور شطر الإيمان» حديث مسلم 223: نسبته للترمذي
                     # بقت مرفوضة (قاعدة مطابقة المجموعة)، فمكانه هنا مش هنا.
                     # «لا ضرر ولا ضرار» ابن ماجه 2340 وهو حسن مش صحيح،
                     # فمش في قايمة المقبول (زي ما sunnah.com مصنّفه).
                     ):
            self.assertIsNone(self.kind(text), text)


class QuoteFrameTests(unittest.TestCase):
    """فعل النقل لوحده مش نسبة: لازم إطار نقل + ذكر النبي."""

    def kind(self, text):
        v = religious.violations(scene(text))
        return v[0]["kind"] if v else None

    def test_a_book_being_described_is_not_a_hadith(self):
        # الجملة اللي وقفت run #19: كلام عن كتاب البخاري، مش نسبة حديث
        self.assertIsNone(self.kind(
            "فاستخلص منها كتاب الجامع الصحيح الذي أخرجه للناس خلاصة لعمل دؤوب استمر سنوات."))

    def test_a_real_attribution_is_still_caught(self):
        self.assertEqual(self.kind("روى فلان عن النبي ﷺ: إنما الأعمال بالنيات."), "hadith")

    def test_a_real_attribution_with_its_source_passes(self):
        self.assertIsNone(self.kind(
            "روى البخاري عن النبي ﷺ: إنما الأعمال بالنيات."))

    def test_akhrajahu_with_a_collector_is_a_citation_not_a_quote(self):
        # «أخرجه أحمد» مصدر، مش إطار نقل: الجملة من غير ذكر النبي مش استشهاد
        self.assertIsNone(self.kind("أخرجه أحمد في مسنده."))


class GuardEditTests(unittest.TestCase):
    """أي مرحلة تعديل: المشهد المخالف يرجع لنصه القديم والبناء يكمل."""

    def _pair(self, n=6, bad=(2,)):
        before = {"scenes": [{"narration": "مشهد عادي رقم %d" % (i + 1), "tts": ""}
                             for i in range(n)]}
        scenes = []
        for i in range(n):
            text = "مشهد عادي رقم %d" % (i + 1)
            if i in bad:
                text += " روى فلان عن النبي ﷺ حديثا بلا مصدر."
            scenes.append({"narration": text, "tts": ""})
        return before, {"scenes": scenes}

    def test_offending_rewrite_is_reverted(self):
        before, after = self._pair()
        out = religious.guard_edit(before, after, {}, where="Proofread",
                                   log=lambda m: None)
        self.assertEqual(out["scenes"][2]["narration"], "مشهد عادي رقم 3")
        self.assertEqual(out["scenes"][3]["narration"], "مشهد عادي رقم 4")

    def test_a_clean_rewrite_is_left_alone(self):
        before, after = self._pair(bad=())
        out = religious.guard_edit(before, after, {}, log=lambda m: None)
        self.assertIs(out, after)

    def test_too_many_reverted_scenes_fail(self):
        before, after = self._pair(n=4, bad=(0, 1))     # 50% > 20%
        with self.assertRaises(PermanentError):
            religious.guard_edit(before, after, {}, log=lambda m: None)

    def test_the_limit_is_configurable(self):
        before, after = self._pair(n=4, bad=(0, 1))
        out = religious.guard_edit(before, after, {"religious_guard_max_dropped_scenes": 0.6},
                                   log=lambda m: None)
        self.assertEqual(out["scenes"][0]["narration"], "مشهد عادي رقم 1")

    def test_a_required_scene_fails(self):
        before, after = self._pair()
        after["scenes"][2]["required"] = True
        with self.assertRaises(PermanentError):
            religious.guard_edit(before, after, {}, log=lambda m: None)


class DropTests(unittest.TestCase):
    """مشهد مخالف واحد يسقط لوحده، والفيديو يكمل."""

    def _data(self, n=6, bad=(2,)):
        scenes = []
        for i in range(n):
            scenes.append({"narration": ("قال النبي إن الصلاة عماد الدين."
                                         if i in bad else "مشهد عادي عن الموضوع.")})
        return {"title": "عنوان", "description": "وصف", "scenes": scenes}

    def test_one_bad_scene_is_dropped_and_the_build_continues(self):
        d = self._data()
        out = religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertEqual(len(out["scenes"]), 5)
        self.assertEqual(out["religious_dropped"], [3])
        self.assertEqual(religious.violations(out), [])

    def test_dropping_more_than_the_limit_fails(self):
        d = self._data(n=6, bad=(1, 2))       # 2/6 = 33% > 20%
        with self.assertRaises(PermanentError) as ctx:
            religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertIn("أكتر من الحد", str(ctx.exception))

    def test_the_limit_is_configurable(self):
        d = self._data(n=6, bad=(1, 2))
        out = religious.check_and_fix(d, lambda p: {"scenes": []},
                                      {"religious_guard_max_dropped_scenes": 0.5},
                                      log=lambda m: None)
        self.assertEqual(len(out["scenes"]), 4)

    def test_a_required_scene_fails_the_build(self):
        d = self._data(n=6)
        d["scenes"][2]["required"] = True
        with self.assertRaises(PermanentError) as ctx:
            religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertIn("مطلوب", str(ctx.exception))

    def test_all_scenes_bad_fails(self):
        d = self._data(n=2, bad=(0, 1))
        with self.assertRaises(PermanentError):
            religious.check_and_fix(d, lambda p: {"scenes": []},
                                    {"religious_guard_max_dropped_scenes": 0.9},
                                    log=lambda m: None)

    def test_title_sentence_is_stripped_not_fatal(self):
        d = self._data(n=6, bad=())
        d["title"] = "عنوان عادي. قال رسول الله: كلام بلا مصدر."
        out = religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertNotIn("قال رسول الله", out["title"])
        self.assertIn("عنوان عادي", out["title"])
        self.assertEqual(len(out["scenes"]), 6)


class PostEditGuardTests(unittest.TestCase):
    """أي مرحلة بتغيّر النص لازم تعيد الفحص، والبناء يقف لو فيه مخالفة."""

    def test_tts_text_is_checked_not_just_narration(self):
        data = {"scenes": [{"narration": "مشهد عادي",
                            "tts": "قال النبي إن الصلاة عماد الدين."}]}
        with self.assertRaises(PermanentError):
            religious.verify_or_raise(data, cfg={}, where="التشكيل")

    def test_clean_text_passes(self):
        data = {"scenes": [{"narration": "مشهد عادي", "tts": "مشهد عادي"}]}
        self.assertIs(religious.verify_or_raise(data, cfg={}), data)

    def test_disabled_guard_does_not_block(self):
        data = {"scenes": [{"narration": "قال النبي إن كذا."}]}
        self.assertIs(religious.verify_or_raise(data, cfg={"religious_guard": False}), data)


class FixTests(unittest.TestCase):
    def setUp(self):
        errors.reset_quota()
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

    def test_uncorrected_hadith_stops_the_build(self):
        # الحذف الصامت اتشال: نص الحارس رفضه مايتنشرش، حتى لو اتصلّح بالحذف
        d = json.loads(json.dumps(SCRIPT))
        with self.assertRaises(PermanentError) as ctx:
            religious.check_and_fix(d, lambda p: {"scenes": []}, {}, log=lambda m: None)
        self.assertIn("hadith", str(ctx.exception))

    def test_model_returning_wrong_shape_stops_the_build(self):
        d = json.loads(json.dumps(SCRIPT))
        with self.assertRaises(PermanentError):
            religious.check_and_fix(d, lambda p: {"scenes": [{"narration": "x"}]}, {},
                                    log=lambda m: None)

    def test_model_error_stops_the_build(self):
        d = json.loads(json.dumps(SCRIPT))

        def boom(prompt):
            raise RuntimeError("gemini down")
        with self.assertRaises(PermanentError):
            religious.check_and_fix(d, boom, {}, log=lambda m: None)

    def test_model_correction_that_still_violates_stops_the_build(self):
        d = json.loads(json.dumps(SCRIPT))
        same = {"scenes": [{"narration": x["narration"]} for x in d["scenes"]]}
        with self.assertRaises(PermanentError):
            religious.check_and_fix(d, lambda p: same, {}, log=lambda m: None)


class FailClosedTests(unittest.TestCase):
    """الحارس بيقفل على الشك: المرجع بيتحقق، والحديث لازم يكون نص بنقبله."""

    def test_the_ayah_index_is_the_real_one(self):
        self.assertEqual(len(religious.SURAH_AYAT), 114)
        self.assertEqual(sum(religious.SURAH_AYAT), 6236)
        self.assertEqual(religious.SURAH_AYAT[1], 286)     # البقرة

    def test_a_fake_ayah_number_is_caught(self):
        issues = religious.issues_in_texts(["قال تعالى: ﴿إنا أعطيناك الكوثر﴾ البقرة 999."])
        self.assertEqual(issues[0]["kind"], "verse")
        self.assertIn("outside surah", issues[0]["why"])

    def test_a_real_reference_without_a_bundled_text_is_not_trusted(self):
        from autovideo.script import quran_corpus
        with mock.patch.object(quran_corpus, "load", lambda *a, **k: None):
            issues = religious.issues_in_texts(
                ["قال تعالى: ﴿إنا أعطيناك الكوثر﴾ سورة الكوثر 1."])
        self.assertEqual(issues[0]["kind"], "verse_unverified")
        self.assertIn("no Quran text bundled", issues[0]["why"])

    def test_an_invented_hadith_with_a_source_shaped_string_is_dropped(self):
        issues = religious.issues_in_texts(
            ["قال رسول الله ﷺ: من قرأ سورة الواقعة كل ليلة رزقه الله كنزا، رواه البخاري."])
        self.assertEqual(issues[0]["kind"], "hadith_unverified")

    def test_an_accepted_hadith_passes(self):
        self.assertEqual(religious.issues_in_texts(
            ["قال رسول الله ﷺ: إنما الأعمال بالنيات، رواه البخاري."]), [])

    def test_an_unknown_surah_name_is_not_trusted(self):
        ok, why = religious.verse_ref_ok("قال تعالى: ﴿كذا﴾ سورة المجهولة 3.")
        self.assertFalse(ok)
        self.assertIn("no readable surah", why)


if __name__ == "__main__":
    unittest.main(verbosity=2)

class QuotaGuardTests(unittest.TestCase):
    """الكوتة خلصت: مفيش نداء تصحيح، والإسقاط بيحصل عادي."""

    def setUp(self):
        errors.reset_quota()

    def tearDown(self):
        errors.reset_quota()

    def _data(self, n=6, bad=(2,)):
        scenes = []
        for i in range(n):
            scenes.append({"narration": ("قال النبي إن الصلاة عماد الدين."
                                         if i in bad else "مشهد عادي عن الموضوع.")})
        return {"title": "عنوان", "description": "وصف", "scenes": scenes}

    def test_a_known_exhausted_quota_skips_the_correction_call(self):
        errors.note_quota()
        called = []
        logs = []
        religious.check_and_fix(self._data(), lambda p: called.append(p) or {},
                                {}, log=logs.append)
        self.assertEqual(called, [], "النداء محكوم عليه بالفشل، فمايتعملش")
        self.assertTrue(any("correction call skipped" in m for m in logs), logs)
        self.assertTrue(any("quota exhausted" in m for m in logs), logs)

    def test_the_drop_still_happens_so_nothing_unchecked_is_published(self):
        errors.note_quota()
        out = religious.check_and_fix(self._data(), lambda p: {}, {},
                                      log=lambda m: None)
        self.assertEqual(len(out["scenes"]), 5, "المشهد المخالف بيتشال والباقي بيكمل")
        self.assertEqual(out["religious_dropped"], [3])
        self.assertEqual(religious.violations(out), [])

    def test_the_call_is_made_again_when_the_quota_is_not_known_to_be_gone(self):
        called = []
        religious.check_and_fix(self._data(), lambda p: called.append(p) or {},
                                {}, log=lambda m: None)
        self.assertEqual(len(called), 1)


class GuardShapeTests(unittest.TestCase):
    def setUp(self):
        errors.reset_quota()
    """لوج الحارس بيقول شكل الرد المرفوض، مش «الشكل غلط» وخلاص."""

    def _data(self):
        scenes = [{"narration": "قال رسول الله ﷺ: من صلى الفجر فهو في ذمة الله."}]
        scenes += [{"narration": "مشهد عادي عن الصحراء رقم %d" % i} for i in range(2, 7)]
        return {"scenes": scenes}

    def _logs(self, reply):
        logs = []
        religious.check_and_fix(self._data(), lambda p: reply, cfg={}, log=logs.append)
        return " | ".join(logs)

    def test_missing_key_is_named(self):
        out = self._logs({"text": "x"})
        self.assertIn("wrong shape", out)
        self.assertIn("no scenes key", out)

    def test_wrong_count_is_named(self):
        out = self._logs({"scenes": [{"narration": "أ"}]})
        self.assertIn("got 1 scene(s), expected 6", out)

    def test_empty_list_is_named(self):
        self.assertIn("scenes is empty", self._logs({"scenes": []}))

    def test_non_object_reply_is_named(self):
        self.assertIn("top level is list", self._logs([{"narration": "أ"}]))
