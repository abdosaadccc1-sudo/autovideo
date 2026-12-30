#!/usr/bin/env python3
"""script/title_rules.py: قواعد العنوان من تقرير vidIQ.

الطول والعنصر الرقمي والقوسين مش ذوق: vidIQ على قناتنا قال إن عنوان أقل من
٥٠ حرف = ٠.٦× المشاهدات، وقوسين = ١.٤×، ورقم = ١.١×. الاختبارات دي بتتأكد
إن القواعد مكتوبة في البرومبت، وإن العنوان الناقص بيتبعت تاني مش بيعدي.
"""
import unittest

import helpers  # noqa: F401

from autovideo.script import title_rules as T
from autovideo.script import writer

GOOD = "قصة أصحاب الأخدود (٥ حقائق من سورة البروج) | حكاية غريبة"


class LengthTests(unittest.TestCase):
    def test_tashkeel_and_extra_spaces_do_not_count(self):
        self.assertEqual(T.length("قِصَّةٌ   صَغِيرَة"), T.length("قصة صغيرة"))

    def test_short_title_is_rejected(self):
        self.assertIn("short", T.problems("قصة قصيرة"))
        self.assertFalse(T.ok("قصة قصيرة"))

    def test_long_title_is_rejected(self):
        self.assertIn("long", T.problems("ا" * (T.MAX_CHARS + 1)))

    def test_a_good_title_passes(self):
        self.assertEqual(T.problems(GOOD), [])
        self.assertTrue(T.ok(GOOD))


class ElementTests(unittest.TestCase):
    def test_needs_brackets(self):
        self.assertIn("no_brackets", T.problems("قصة أصحاب الأخدود ٥ حقائق من سورة البروج"))

    def test_needs_a_number(self):
        self.assertIn("no_number", T.problems("قصة أصحاب الأخدود (حقائق من سورة البروج) هنا"))

    def test_arabic_indic_digits_count_as_numbers(self):
        self.assertTrue(T.has_number("أذكار الصباح (٧ أذكار)"))
        self.assertTrue(T.has_number("عام 2026 (سنة)"))
        self.assertFalse(T.has_number("أذكار الصباح (سبع أذكار)"))

    def test_both_bracket_shapes_count(self):
        self.assertTrue(T.has_brackets("عنوان (قوسين)"))
        self.assertTrue(T.has_brackets("عنوان [مربعين]"))
        self.assertFalse(T.has_brackets("عنوان من غير قوسين"))

    def test_describe_says_what_is_wrong_in_arabic(self):
        text = T.describe(T.problems("قصة"))
        self.assertIn("حرف", text)
        self.assertIn("قوسين", text)


class PromptTests(unittest.TestCase):
    def test_the_rules_reach_the_writer_prompt(self):
        p = writer.script_prompt("اختر موضوعا", "المجال: قصص", 5, 60, "قصة")
        self.assertIn("٤٥ حرفا على الأقل", p)
        self.assertIn("قوسين", p)
        self.assertIn("رقمي", p)


class GenerateTests(unittest.TestCase):
    def _script(self, title):
        return {"topic": "موضوع جديد (New topic)", "title": title,
                "scenes": [{"narration": "مشهد", "tts": "مشهد"}]}

    def test_a_short_title_is_asked_again(self):
        answers = [self._script("قصة قصيرة"), self._script(GOOD)]
        prompts = []

        def gem(prompt):
            prompts.append(prompt)
            return answers.pop(0)
        d = writer.generate("head", "topic", 1, 20, "قصة", gemini_fn=gem)
        self.assertEqual(d["title"], GOOD)
        self.assertEqual(len(prompts), 2, "العنوان القصير لازم يتبعت تاني")

    def test_after_four_bad_titles_it_continues_with_the_longest(self):
        short = self._script("قصة")
        longer = self._script("قصة أصحاب الأخدود (٥ حقائق)")
        answers = [short, longer, short, short]

        def gem(_prompt):
            return answers.pop(0)
        d = writer.generate("head", "topic", 1, 20, "قصة", gemini_fn=gem)
        self.assertEqual(d["title"], "قصة أصحاب الأخدود (٥ حقائق)",
                         "مايوقفش النشر: بيكمّل بالأطول")


if __name__ == "__main__":
    unittest.main(verbosity=2)
