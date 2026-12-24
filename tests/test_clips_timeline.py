#!/usr/bin/env python3
"""الخط الزمني: من vtt المشاهد لأوقات الجمل، ومن نص المشهد لما مافيش ترجمة.

مافيش ffmpeg هنا: المدة بتيجي من دالة بتتحط في الاختبار، والـvtt ملف نصي
عادي في مجلد مؤقت.
"""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.clips.select import Cue
from autovideo.clips.timeline import (parse_vtt, sentences_from_cues,
                                      sentences_from_scenes, timeline_from_job)

EDGE_VTT = """WEBVTT

00:00:00.100 --> 00:00:00.600
في عام

00:00:00.600 --> 00:00:01.400
ألف وتسعمائة وتسعة وستون.

00:00:01.400 --> 00:00:02.000
ظهرت إشارة

00:00:02.000 --> 00:00:02.900
غريبة في السماء.
"""


class ParseTests(unittest.TestCase):
    def test_it_reads_edge_tts_cues(self):
        cues = parse_vtt(EDGE_VTT)
        self.assertEqual(len(cues), 4)
        self.assertAlmostEqual(cues[0][0], 0.1, places=3)
        self.assertAlmostEqual(cues[0][1], 0.6, places=3)
        self.assertEqual(cues[0][2], "في عام")
        self.assertAlmostEqual(cues[-1][1], 2.9, places=3)

    def test_it_accepts_comma_decimals_cue_ids_and_settings(self):
        raw = ("WEBVTT\n\n1\n00:00:01,000 --> 00:00:02,500 align:start position:0%\n"
               "<c>نص</c> فيه وسم\n")
        cues = parse_vtt(raw)
        self.assertEqual(len(cues), 1)
        self.assertAlmostEqual(cues[0][0], 1.0, places=3)
        self.assertAlmostEqual(cues[0][1], 2.5, places=3)
        self.assertEqual(cues[0][2], "نص فيه وسم", "الوسوم لازم تتشال من النص")

    def test_a_broken_or_empty_file_gives_nothing(self):
        self.assertEqual(parse_vtt(""), [])
        self.assertEqual(parse_vtt("WEBVTT\n\nملاحظة من غير وقت\n"), [])


class SentenceTests(unittest.TestCase):
    def test_cues_join_into_a_sentence_at_the_full_stop(self):
        cues = [Cue(0.0, 1.0, "في عام", 0),
                Cue(1.0, 2.0, "ألف وتسعمائة.", 0),
                Cue(2.0, 3.0, "ثم حدث شيء.", 0)]
        sentences = sentences_from_cues(cues)
        self.assertEqual(len(sentences), 2)
        self.assertEqual(sentences[0].text, "في عام ألف وتسعمائة.")
        self.assertEqual((sentences[0].start, sentences[0].end), (0.0, 2.0))
        self.assertEqual(sentences[1].text, "ثم حدث شيء.")

    def test_a_scene_change_ends_a_sentence_even_without_punctuation(self):
        cues = [Cue(0.0, 1.0, "كلام مش مقطوع", 0),
                Cue(9.0, 10.0, "مشهد جديد.", 1)]
        sentences = sentences_from_cues(cues)
        self.assertEqual(len(sentences), 2)
        self.assertTrue(sentences[0].ends_scene)
        self.assertTrue(sentences[1].starts_scene)

    def test_the_first_and_last_sentence_of_each_scene_are_marked(self):
        cues = [Cue(0.0, 1.0, "أ.", 0), Cue(1.0, 2.0, "ب.", 0),
                Cue(3.0, 4.0, "ج.", 1), Cue(4.0, 5.0, "د.", 1)]
        sentences = sentences_from_cues(cues)
        self.assertEqual([s.starts_scene for s in sentences],
                         [True, False, True, False])
        self.assertEqual([s.ends_scene for s in sentences],
                         [False, True, False, True])

    def test_no_subtitles_falls_back_to_the_scene_text(self):
        scenes = [{"narration": "جملة أولى. جملة ثانية طويلة شوية."}]
        sentences = sentences_from_scenes(scenes, [0.0], [20.0])
        self.assertEqual(len(sentences), 2)
        self.assertGreater(sentences[1].seconds, sentences[0].seconds,
                           "الوقت بيتوزع بنسبة طول الجملة")


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.work, ignore_errors=True)

    def _write(self, name, text):
        with open(os.path.join(self.work, name), "w", encoding="utf-8") as f:
            f.write(text)

    def _duration(self, path):
        return 10.5 if path.endswith("0.mp4") else 10.0

    def test_vtt_times_are_shifted_to_the_final_video(self):
        self._write("0.vtt", "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nجملة أولى.\n\n"
                             "00:00:02.000 --> 00:00:03.000\nجملة ثانية.\n")
        self._write("1.vtt", "WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nجملة ثالثة.\n")
        job = {"scenes": [{}, {}], "scene_starts": [0.0, 10.0]}
        sentences = timeline_from_job(job, self.work, self._duration)
        self.assertEqual([s.text for s in sentences],
                         ["جملة أولى.", "جملة ثانية.", "جملة ثالثة."])
        self.assertAlmostEqual(sentences[2].start, 10.0, places=3)

    def test_a_cue_inside_the_crossfade_is_dropped(self):
        # المشهد الأول 10.5 ثانية والانتقال بياكل آخر 0.5: سطر بيخلص بعد
        # 10.0 مش بيتحسب، لأن صوته اتداخل مع المشهد اللي بعده
        self._write("0.vtt", "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nجملة أولى.\n\n"
                             "00:00:10.200 --> 00:00:10.600\nسطر في الانتقال.\n")
        self._write("1.vtt", "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nجملة تانية.\n")
        job = {"scenes": [{}, {}], "scene_starts": [0.0, 10.0]}
        sentences = timeline_from_job(job, self.work, self._duration)
        self.assertNotIn("سطر في الانتقال.", [s.text for s in sentences])

    def test_no_vtt_at_all_falls_back_to_the_scene_text(self):
        job = {"scenes": [{"tts": "أول جملة. تاني جملة."}, {"tts": "تالت جملة."}],
               "scene_starts": [0.0, 10.0]}
        sentences = timeline_from_job(job, self.work, self._duration)
        self.assertEqual(len(sentences), 3)
        self.assertAlmostEqual(sentences[2].start, 10.0, places=3)

    def test_a_job_without_scene_starts_gives_an_empty_timeline(self):
        job = {"scenes": [{}], "scene_starts": []}
        self.assertEqual(timeline_from_job(job, self.work, self._duration), [])


if __name__ == "__main__":
    unittest.main()
