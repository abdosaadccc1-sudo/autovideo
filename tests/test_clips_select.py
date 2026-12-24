#!/usr/bin/env python3
"""اختيار حدود المقاطع: على نهايات الجمل وبدايات المشاهد، مش كل X ثانية.

الاختبارات دي حساب بحت - مافيش ffmpeg ولا ملفات ولا شبكة - فبتقول بالظبط
ليه الحد ده اتختار: أي جملة بدأت المقطع، وأنهي جملة قفلته، وليه.
"""
import os
import unittest

import helpers  # noqa: F401

from autovideo.clips.config import from_config
from autovideo.clips.select import Sentence, choose_clips, refers_backwards

CC = from_config({})


def sent(start, end, text, scene=0, starts_scene=False, ends_scene=False):
    return Sentence(start=start, end=end, text=text, scene=scene,
                    starts_scene=starts_scene, ends_scene=ends_scene)


def timeline(scenes):
    """[(مدة, نص)] لكل مشهد → جمل بأوقات متتالية، أول وآخر جملة معلّمين."""
    out = []
    at = 0.0
    for si, spec in enumerate(scenes):
        for k, (dur, text) in enumerate(spec):
            out.append(sent(at, at + dur, text, scene=si,
                            starts_scene=(k == 0),
                            ends_scene=(k == len(spec) - 1)))
            at += dur
    return out


def three_scenes():
    """90 ثانية: 3 مشاهد × 30 ثانية، كل مشهد 6 جمل 5 ثواني."""
    scene = [(2.5, "في عام ألف وتسعمائة وتسعة وستون."),
             (5.5, "ظهرت إشارة غريبة في السماء فوق أمريكا."),
             (5.5, "كانت الإشارة قوية وواضحة ولم تتكرر أبدًا."),
             (5.5, "بقي العلماء في حيرة من أمرهم لعقود."),
             (5.5, "هل كانت رسالة من كائنات أخرى؟"),
             (5.5, "هذا ما سنعرفه في هذا الفيديو.")]
    return timeline([scene, scene, scene])


class BoundaryTests(unittest.TestCase):
    def test_every_clip_starts_and_ends_on_a_sentence_edge(self):
        sentences = three_scenes()
        starts = {s.start for s in sentences}
        ends = {s.end for s in sentences}
        sel = choose_clips(sentences, CC, total_seconds=90.0)
        self.assertTrue(sel.clips)
        for clip in sel.clips:
            self.assertIn(clip.start, starts, "المقطع بدأ في نص جملة")
            self.assertIn(clip.end, ends, "المقطع وقف في نص جملة")

    def test_clip_lengths_stay_inside_the_limits(self):
        sel = choose_clips(three_scenes(), CC, total_seconds=90.0)
        self.assertTrue(sel.clips)
        for clip in sel.clips:
            self.assertGreaterEqual(clip.seconds, CC.min_seconds - 1e-6)
            self.assertLessEqual(clip.seconds, CC.max_seconds + 1e-6)

    def test_a_ninety_second_video_gives_three_to_five_clips(self):
        sel = choose_clips(three_scenes(), CC, total_seconds=90.0)
        self.assertGreaterEqual(len(sel.clips), 3)
        self.assertLessEqual(len(sel.clips), 5)

    def test_clips_never_overlap(self):
        sel = choose_clips(three_scenes(), CC, total_seconds=90.0)
        ordered = sorted(sel.clips, key=lambda c: c.start)
        for a, b in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(b.start, a.end - 1e-6,
                                    "مقطعين متداخلين")

    def test_a_short_video_packs_adjacent_clips_and_says_so(self):
        # 90 ثانية مش هتوسع 3 مقاطع 30 ثانية وبينهم 8 ثواني، فبنجيبهم جنب
        # بعضها بدل ما نرجع بمقطعين - والسبب مكتوب في الخطة.
        sel = choose_clips(three_scenes(), CC, total_seconds=90.0)
        packed = [c for c in sel.clips
                  if any("packed" in r for r in c.reasons)]
        self.assertTrue(packed)

    def test_each_plan_says_why_its_boundaries_were_chosen(self):
        sel = choose_clips(three_scenes(), CC, total_seconds=90.0)
        for clip in sel.clips:
            self.assertTrue(clip.reasons, "مقطع من غير سبب مكتوب")
            self.assertTrue(any("long" in r for r in clip.reasons))
        self.assertTrue(any("scene" in r for c in sel.clips for r in c.reasons))


class HookTests(unittest.TestCase):
    def test_a_long_first_sentence_is_not_used_as_a_hook(self):
        # 7.5 ثانية: أطول من نافذة الخطّاف (6 ثواني)، فمايتاخدش كخطّاف.
        scenes = [[(7.5, "في قديم الزمان وكان هناك ملك عظيم يحكم مدينة كبيرة."),
                   (5.0, "خرج الملك يومًا إلى الصحراء وحده."),
                   (5.0, "وهناك وجد شيئًا لم يره من قبل."),
                   (5.0, "عاد إلى قصره وهو يفكر فيما رأى."),
                   (5.0, "وجمع العلماء والحكماء حوله."),
                   (4.0, "وسألهم عن معنى ما رآه.")]]
        sentences = timeline(scenes)
        sel = choose_clips(sentences, CC, total_seconds=31.5)
        for clip in sel.clips:
            self.assertNotEqual(clip.start, 0.0,
                                "جملة 7.5 ثانية اتاخدت كخطّاف")

    def test_a_sentence_that_refers_backwards_is_not_a_hook(self):
        self.assertTrue(refers_backwards("ثم ذهب إلى المدينة."))
        self.assertTrue(refers_backwards("لكن الأمر لم يكن سهلًا."))
        self.assertTrue(refers_backwards("وهذا ما حدث بالفعل."))
        self.assertFalse(refers_backwards("في عام ألف وتسعمائة وتسعة وستون."))
        scenes = [[(2.0, "بدأت القصة في قرية صغيرة."),
                   (5.0, "ثم انتقل الرجل إلى المدينة الكبيرة."),
                   (5.0, "وعمل هناك في التجارة سنوات طويلة."),
                   (5.0, "وبعدها رجع إلى قريته الأولى."),
                   (5.0, "ووجدها قد تغيرت تمامًا."),
                   (5.0, "وهذا ما ساعده على فهم الحياة.")]]
        sel = choose_clips(timeline(scenes), CC, total_seconds=27.0)
        for clip in sel.clips:
            self.assertNotEqual(clip.start, 2.0,
                                "جملة بتبدأ بـ«ثم» اتاخدت كخطّاف")

    def test_a_question_hook_scores_higher_than_a_flat_one(self):
        # نفس الهندسة بالظبط، الفرق الوحيد إن واحدة سؤال
        flat = timeline([[(2.0, "بدأت القصة في قرية صغيرة."),
                          (5.0, "وعمل هناك في التجارة سنوات طويلة."),
                          (5.0, "وبعدها رجع إلى قريته الأولى."),
                          (5.0, "ووجدها قد تغيرت تمامًا."),
                          (5.0, "وسأل الناس عن السبب."),
                          (5.0, "وقالوا له إن المدينة وصلتها."),
                          (3.0, "وانتهت الحكاية هنا.")]])
        ask = timeline([[(2.0, "هل كانت رسالة من كائنات أخرى؟"),
                         (5.0, "وعمل هناك في التجارة سنوات طويلة."),
                         (5.0, "وبعدها رجع إلى قريته الأولى."),
                         (5.0, "ووجدها قد تغيرت تمامًا."),
                         (5.0, "وسأل الناس عن السبب."),
                         (5.0, "وقالوا له إن المدينة وصلتها."),
                         (3.0, "وانتهت الحكاية هنا.")]])
        a = choose_clips(flat, CC, total_seconds=30.0).clips[0]
        b = choose_clips(ask, CC, total_seconds=30.0).clips[0]
        self.assertGreater(b.score, a.score)
        self.assertIn("hook is a question", b.reasons)


class PlacementTests(unittest.TestCase):
    def test_a_scene_change_beats_a_mid_scene_start(self):
        sentences = three_scenes()
        cc = from_config({"clip_count": 3})
        sel = choose_clips(sentences, cc, total_seconds=90.0)
        self.assertTrue(sel.clips)
        for clip in sel.clips:
            self.assertEqual(clip.start % 30.0, 0.0,
                             "المقطع بدأ في نص مشهد مش عند بدايته")
            self.assertIn("starts at a scene change", clip.reasons)

    def test_a_long_video_keeps_a_gap_between_clips(self):
        scene = [(2.5, "في عام ألف وتسعمائة وتسعة وستون."),
                 (5.5, "ظهرت إشارة غريبة في السماء فوق أمريكا."),
                 (5.5, "كانت الإشارة قوية وواضحة ولم تتكرر أبدًا."),
                 (5.5, "بقي العلماء في حيرة من أمرهم لعقود."),
                 (5.5, "هل كانت رسالة من كائنات أخرى؟"),
                 (5.5, "هذا ما سنعرفه في هذا الفيديو.")]
        sentences = timeline([scene] * 7)          # 210 ثانية
        sel = choose_clips(sentences, from_config({}), total_seconds=210.0)
        self.assertGreaterEqual(len(sel.clips), 3)
        ordered = sorted(sel.clips, key=lambda c: c.start)
        for a, b in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(b.start, a.end + CC.min_gap_seconds - 1e-6)

    def test_ending_with_the_scene_beats_a_closer_target(self):
        # المشهد ب يخلص عند 32 ثانية، والهدف 30: نهاية المشهد أهم من الهدف
        scenes = [[(2.0, "في عام ألف وتسعمائة وتسعة وستون."),
                   (5.0, "ظهرت إشارة غريبة في السماء."),
                   (5.0, "كانت قوية وواضحة ولم تتكرر."),
                   (5.0, "بقي العلماء في حيرة لعقود."),
                   (5.0, "هل كانت رسالة من كائنات أخرى؟"),
                   (5.0, "هذا ما سنعرفه الآن."),
                   (5.0, "الحقيقة أغرب من الخيال.")]]
        sentences = timeline(scenes)
        sel = choose_clips(sentences, from_config({"clip_count": 3}),
                           total_seconds=32.0)
        self.assertTrue(sel.clips)
        clip = sel.clips[0]
        self.assertEqual(clip.end, 32.0)
        self.assertIn("ends with the scene", clip.reasons)

    def test_the_count_is_capped_by_the_config(self):
        cc = from_config({"clip_count": 5})
        sel = choose_clips(three_scenes(), cc, total_seconds=90.0)
        self.assertLessEqual(len(sel.clips), 5)


class TooShortTests(unittest.TestCase):
    def test_a_video_shorter_than_the_minimum_gives_no_clips(self):
        sentences = timeline([[(2.0, "جملة قصيرة."), (3.0, "وجملة تانية.")]])
        sel = choose_clips(sentences, CC, total_seconds=5.0)
        self.assertEqual(sel.clips, [])
        self.assertIn("video_too_short", sel.rejected)

    def test_an_empty_timeline_says_so(self):
        sel = choose_clips([], CC, total_seconds=0.0)
        self.assertEqual(sel.clips, [])
        self.assertIn("no_sentences", sel.rejected)


if __name__ == "__main__":
    unittest.main()
