#!/usr/bin/env python3
"""حارس الـCTA: سطر الاشتراك صح، والكلمة الغلط بتتصحح قبل الرندر.

الحراسة: سطر الـCTA في البرومبت فيه «الاشتراك» ومفيهوش «الإشترال»، والنموذج
لو رجّع النسخة الغلط بتتصحح تلقائيًا (مشكّلة ومسطّرة)، والكلمات المشكوك
فيها بتتسجل للمراجعة من غير ما تتغيّر، والنص الصح ما بيتلمسش.
"""
import unittest

import helpers  # noqa: F401

from autovideo.script import cta_guard as G
from autovideo.script import writer


class PromptTests(unittest.TestCase):
    def test_the_cta_line_in_the_prompt_is_correct(self):
        p = writer.script_prompt("هيدر", "موضوع", 10, 300, "قصة")
        self.assertIn("الاشتراك", p)
        self.assertNotIn("الإشترال", p)
        self.assertIn(G.CTA_LINE, p)

    def test_the_constant_itself_is_correct(self):
        self.assertIn("الاشتراك", G.CTA_LINE)
        self.assertNotIn("الإشترال", G.CTA_LINE)


class FixTests(unittest.TestCase):
    def test_fixes_the_bare_typo(self):
        out, n = G.fix_text("لا تنسى الاشترال في القناة")
        self.assertEqual(out, "لا تنسى الاشتراك في القناة")
        self.assertEqual(n, 1)

    def test_fixes_the_diacritized_typo(self):
        out, n = G.fix_text("لَا تَنْسَى الْإِشْتِرَالَ فِي الْقَنَاةِ")
        self.assertEqual(n, 1)
        self.assertIn("الْاِشْتِرَاك", out)
        self.assertNotIn("رَال", out)

    def test_fixes_the_hamza_spelling(self):
        out, n = G.fix_text("لا تنسى الإشتراك")
        self.assertEqual(out, "لا تنسى الاشتراك")
        self.assertEqual(n, 1)

    def test_correct_text_is_untouched(self):
        text = "لو عجبك المحتوى، لا تنسى الاشتراك وتفعيل زر الجرس."
        out, n = G.fix_text(text)
        self.assertEqual(out, text)
        self.assertEqual(n, 0)

    def test_whole_word_only(self):
        # الكلمة جوه كلمة أطول ماتتلمسش
        out, n = G.fix_text("الاشترالات القديمة")
        self.assertEqual(n, 0)
        self.assertEqual(out, "الاشترالات القديمة")

    def test_fix_script_covers_scenes_and_copy(self):
        d = {"title": "عنوان", "description": "لا تنسى الاشترال",
             "scenes": [{"narration": "الاشترال مهم", "tts": "الْإِشْتِرَالَ مهم"},
                        {"narration": "نص سليم", "tts": "نص سليم"}]}
        n = G.fix_script(d)
        self.assertEqual(n, 3)
        self.assertNotIn("الاشترال", str(d))
        self.assertIn("الاشتراك", d["description"])

    def test_the_cta_line_uses_the_right_verb_forms(self):
        """«أَعْجَبَك» و«تَنْسَ» — السطر ده بيتقال في كل فيديو."""
        self.assertIn("أَعْجَبَك", G.CTA_LINE)
        self.assertIn("تَنْسَ", G.CTA_LINE)
        self.assertNotIn("عجبك المحتوى", G.CTA_LINE)
        self.assertNotIn("تنسى", G.CTA_LINE)

    def test_the_writer_prompt_carries_the_cta_line_and_the_preposition_rule(self):
        from autovideo.script import writer
        p = writer.script_prompt("اختر موضوعا", "المجال: قصص", 5, 60, "قصة")
        self.assertIn(G.CTA_LINE if G.CTA_LINE in p else "أَعْجَبَك", p)
        self.assertIn("بِهَذَا", p)
        self.assertIn("أَعْجَبَك", p)

    def test_khul_is_fixed_and_khifa_stays_for_review(self):
        """«خلع» تشكيل غلط فبيتصحح، و«الخفاء» كلمة سليمة فبتفضل تحذير."""
        text, n = G.fix_text("خُلْعَ الْخِفَاءِ فِي السَّفَرِ")
        self.assertEqual(n, 1)
        self.assertIn("خَلْعَ", text)
        self.assertIn("الْخِفَاءِ", text)

    def test_khul_plain_form_gets_the_right_diacritics(self):
        text, n = G.fix_text("خلع الخفاء")
        self.assertEqual(n, 1)
        self.assertEqual(text, "خَلْعَ الخفاء")

    def test_scan_flags_khifa_with_a_suggestion(self):
        d = {"scenes": [{"narration": "خلع الخفاء في البرد", "tts": ""}]}
        self.assertEqual(G.scan(d), [("الخفاء", 1)])
        self.assertEqual(G.hint_for("الخفاء"), "الْخُفَّيْن")
        self.assertEqual(G.hint_for("كلمة تانية"), "")

    def test_khifa_is_not_in_the_auto_fix_table(self):
        self.assertNotIn("الخفاء", G.WRONG_WORDS)
        self.assertIn("الخفاء", G.SUSPECT_WORDS)


class GenerateTests(unittest.TestCase):
    def _fake(self, cta):
        def fn(_prompt):
            return {"topic": "موضوع جديد", "title": "عنوان",
                    "scenes": [{"narration": "جملة أولى.", "tts": "جملة أولى.",
                                "image_prompt": "a place"},
                               {"narration": cta, "tts": cta, "image_prompt": "a place"}]}
        return fn

    def test_generate_returns_a_corrected_cta(self):
        d = writer.generate("هيدر", "موضوع", 2, 40, "قصة",
                            gemini_fn=self._fake("لا تنسى الاشترال في القناة"),
                            cfg={})
        self.assertIn("الاشتراك", d["scenes"][1]["narration"])
        self.assertNotIn("الاشترال", d["scenes"][1]["narration"])


if __name__ == "__main__":
    unittest.main()
