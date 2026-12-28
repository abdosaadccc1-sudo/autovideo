"""اختبارات حلقات القصص: تحليل المستند، حسبة الفريمات، ورفض الحارس."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from autovideo.stories import scriptdoc


SAMPLE = """# حكايات النور — الحلقة 1
المصدر: البخاري (3464)، ومسلم (2964).
ملاحظة للرسم: المَلَك لا يُرسم.

## 1. المقدمة
هل جرّبتَ أن تدعو اللهَ بشيءٍ؟
حكايتُنا اليوم عن ثلاثةِ رجال.

## 2. الرجال الثلاثة
كان في بني إسرائيل ثلاثةُ رجال.
والثالثُ أعمى.
"""


class ParseTest(unittest.TestCase):
    def test_sections_and_lines(self):
        doc = scriptdoc.parse(SAMPLE)
        self.assertEqual(len(doc.sections), 2)
        self.assertEqual(doc.sections[0][0], "1. المقدمة")
        self.assertEqual(doc.count_lines(), 4)
        self.assertIn("المصدر", doc.meta[0])

    def test_roundtrip_markdown(self):
        doc = scriptdoc.parse(SAMPLE)
        again = scriptdoc.parse(doc.to_markdown())
        self.assertEqual([h for h, _ in again.sections], [h for h, _ in doc.sections])
        self.assertEqual(again.lines, doc.lines)

    def test_no_sections_is_blocked(self):
        with self.assertRaises(scriptdoc.StoryBlocked):
            scriptdoc.parse("نص من غير أي قسم")

    def test_json_shape(self):
        doc = scriptdoc.from_json({"title": "ت", "sections": [{"heading": "1. أ", "lines": ["سطر"]}]})
        self.assertEqual(doc.count_lines(), 1)
        with self.assertRaises(scriptdoc.StoryBlocked):
            scriptdoc.from_json({"sections": [{"heading": "", "lines": ["س"]}]})


class FramesTest(unittest.TestCase):
    def test_gap_and_rounding(self):
        self.assertEqual(scriptdoc.frames_for(2.0, 24, 0.35), 56)
        self.assertEqual(scriptdoc.frames_for(0, 24, 0.35), 8)

    def test_never_zero(self):
        self.assertGreaterEqual(scriptdoc.frames_for(-5, 24, 0), 1)
        self.assertGreaterEqual(scriptdoc.frames_for("bad", 24, 0), 1)


class WordSyncTest(unittest.TestCase):
    VTT = ("WEBVTT\n\n00:00:00.100 --> 00:00:00.600\nهل\n\n"
           "00:00:00.600 --> 00:00:01.200\nسمعت\n\n"
           "00:00:01.200 --> 00:00:02.000\nعن ثلاثة\n")

    def test_vtt_words(self):
        import tempfile, os
        from autovideo.stories import words
        p = os.path.join(tempfile.mkdtemp(), "1.vtt")
        open(p, "w", encoding="utf-8").write(self.VTT)
        cues = words.parse_vtt(p)
        self.assertEqual(len(cues), 3)
        timed, mode = words.words_for("هل سمعت عن ثلاثة", cues, 2.0)
        self.assertEqual(mode, "vtt-words")
        self.assertEqual(len(timed), 4)
        self.assertAlmostEqual(timed[0][1], 0.1, places=2)
        self.assertAlmostEqual(timed[-1][2], 2.0, places=2)

    def test_no_vtt_is_marked_estimated(self):
        from autovideo.stories import words
        timed, mode = words.words_for("كلمة تانية", [], 1.4)
        self.assertEqual(mode, "estimated")
        self.assertEqual(len(timed), 2)
        self.assertAlmostEqual(timed[-1][2], 1.4, places=2)


class ComposeTest(unittest.TestCase):
    def test_beats_from_keywords(self):
        from autovideo.stories import compose
        self.assertEqual(compose.beat("2. الكهف", ["صخرة سدت الباب"]), "cave")
        self.assertEqual(compose.beat("3. الليل", ["نجوم في السماء"]), "night")
        self.assertEqual(compose.beat("4. المال", ["إبل وبقر وغنم"]), "herd")
        self.assertIn("cast", compose.spec_for("أي حاجة", ["مشي في الطريق"]))

    def test_every_spec_is_renderable(self):
        """كل نوع في الكاست لازم يكون له رسم في scene.html.

        القايمة كانت مكتوبة بالإيد وفضلت ناقصة (crown/throne/fire/sea/boat
        موجودين في الرسم ومش في القايمة)، فأي مشهد جديد كان بيقع الاختبار من
        غير سبب حقيقي. هنا بنقرا الأنواع من الرسم نفسه.
        """
        import re
        from autovideo.stories import compose
        html = open(os.path.join(ROOT, "autovideo", "stories", "scene.html"),
                    encoding="utf-8").read()
        block = re.search(r"const PRIM=\{(.*?)\};", html, re.S)
        self.assertIsNotNone(block, "مفيش PRIM في scene.html")
        prims = set(re.findall(r"(\w+):\s*it\s*=>", block.group(1)))
        self.assertTrue(prims, "PRIM فاضي")
        for name, spec in compose.SPECS.items():
            self.assertIn("bg", spec, name)
            self.assertIsInstance(spec["cast"], list, name)
            for item in spec["cast"]:
                self.assertIn(item["k"], prims,
                              "%s: النوع %r مالوش رسم في scene.html" % (name, item["k"]))


class VarietyTest(unittest.TestCase):
    def test_repeats_are_broken_up(self):
        from autovideo.stories import compose
        doc = scriptdoc.parse("""# ت
## 1. الكهف
دخلوا كهفًا.
## 2. الصخرة
صخرة سدت الباب.
## 3. الحيلة
قال بعضهم لبعض.
""")
        beats = compose.beats_for(doc)
        self.assertGreater(len(set(beats)), 1, beats)

    def test_lesson_beats_herd(self):
        from autovideo.stories import compose
        self.assertEqual(compose.beat("9. الدرس", ["فما نجا القوم بمال ولا بحيلة"]), "light")


class GuardBlockTest(unittest.TestCase):
    def test_issues_block_the_episode(self):
        from autovideo.stories import episode
        doc = scriptdoc.parse(SAMPLE)
        episode.assert_guard_clean(doc, [], log=lambda *a, **k: None)
        with self.assertRaises(SystemExit):
            episode.assert_guard_clean(doc, [{"kind": "hadith", "why": "بلا مصدر", "sentence": "س"}],
                                       log=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
