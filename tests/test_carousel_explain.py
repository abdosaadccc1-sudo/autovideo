"""كاروسيل الشرح: مصدر الآية، ربط التفسير بالآية، والفشل المقفول.

القاعدة اللي الاختبارات دي بتحميها: مفيش نص ديني يدخل الشريحة إلا من مصدر
متحقق منه، ولو المصدر مش مطابق للبصمة البناء بيقف بدل ما ينشر نص مخترع.
"""
import json
import os
import shutil
import tempfile
import unittest

from autovideo.carousel import explain
from autovideo.errors import PermanentError
from autovideo.script import corpus


class TafsirFileTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "tafsir.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, verses):
        payload = json.dumps({"_meta": {"source": explain.TAFSIR_SOURCE},
                              "tafsir": verses}, ensure_ascii=False, indent=1) + "\n"
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(payload)

    def test_repo_file_is_pinned_and_readable(self):
        verses, why = explain.load()
        self.assertEqual(why, "", "ملف التفسير في الريبو مش مطابق للبصمة: %s" % why)
        self.assertIn("2:153", verses)

    def test_hash_mismatch_fails_closed(self):
        self._write({"2:153": "نص مزوّد"})
        verses, why = explain.load(self.path)
        self.assertEqual(verses, {})
        self.assertIn("بصمة", why)
        with self.assertRaises(PermanentError):
            explain.tafsir_for("2:153", self.path)

    def test_missing_verse_is_an_error_not_empty_text(self):
        with self.assertRaises(PermanentError):
            explain.tafsir_for("1:1")


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.quran = corpus.load_quran()

    def test_verse_comes_from_the_verified_uthmani_text(self):
        if not self.quran:
            self.skipTest("ملف النص العثماني مش موجود في البيئة دي")
        for key in ("2:153", "94:5"):
            self.assertEqual(explain.verse(key), self.quran[key].strip())

    def test_tafsir_is_tied_to_the_right_verse(self):
        a = explain.tafsir_for("2:153")
        b = explain.tafsir_for("94:5")
        self.assertNotEqual(a, b)
        self.assertIn("الصابرين", a)
        self.assertIn("فرجًا", b)

    def test_tafsir_has_no_html_tags(self):
        for key in ("2:153", "94:5", "13:28"):
            self.assertNotIn("<", explain.tafsir_for(key))

    def test_ref_label_names_the_surah(self):
        self.assertEqual(explain.ref_label("2:153"), "سورة البقرة: 153")
        self.assertEqual(explain.ref_label("94:5"), "سورة الشرح: 5")


class SplitTests(unittest.TestCase):
    def test_split_keeps_every_word(self):
        text = explain.tafsir_for("2:153")
        parts = explain.split(text, max_chunks=3)
        self.assertTrue(parts)
        self.assertLessEqual(len(parts), 3)
        joined = " ".join(parts)
        self.assertEqual(len(joined.split()), len(text.split()),
                         "كلام ضاع في التقسيم")

    def test_split_balances_short_first_sentence(self):
        parts = explain.split(explain.tafsir_for("2:153"), max_chunks=3)
        self.assertGreater(len(parts[0]), 60, "الجزء الأول قصير أوي")


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.calls = []

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _render(self, style, role, text, out, sub=""):
        self.calls.append((role, text, sub))
        with open(out, "wb") as fh:
            fh.write(b"x")
        return out

    def test_order_is_cover_verse_tafsir_cta(self):
        paths = explain.build("94:5", self.dir, style="a", render_fn=self._render,
                              log=lambda *a: None)
        roles = [c[0] for c in self.calls]
        self.assertEqual(roles[0], "cover")
        self.assertEqual(roles[1], "verse")
        self.assertEqual(roles[-1], "cta")
        self.assertTrue(all(r == "body" for r in roles[2:-1]))
        self.assertEqual(len(paths), len(self.calls))
        self.assertEqual(os.path.basename(paths[0]), "style_a_01.jpg")

    def test_verse_slide_carries_the_reference(self):
        explain.build("2:153", self.dir, style="b", render_fn=self._render,
                      log=lambda *a: None)
        role, text, sub = self.calls[1]
        self.assertEqual(role, "verse")
        self.assertEqual(sub, "سورة البقرة: 153")


if __name__ == "__main__":
    unittest.main()
