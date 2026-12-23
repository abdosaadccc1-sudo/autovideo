#!/usr/bin/env python3
"""برومبت الصورة: موضوع ملموس من المشهد، وقت، ستايل ثابت، ونفي صريح.

الحالة اللي بيمنعها: كورة منصهرة فيها جبال على مشهد أصحاب الكهف، وميركاتس
على مشهد راجل بيضحّك الناس.
"""
import contextlib
import io
import unittest

import helpers  # noqa: F401

from autovideo.media import depiction
from autovideo.media import images as I

STYLE = "documentary photograph, cinematic natural light"
CAVE = {"search_query": "cave rock",
        "image_prompt": "dark cave entrance in a rocky mountain",
        "narration": "أصحاب الكهف دخلوا الكهف ولبثوا فيه سنين"}
NO_SUBJECT = {"search_query": "", "image_prompt": "",
              "narration": "راجل ضحّك الناس في السوق بكلامه"}
MEERKATS = {"search_query": "meerkats standing desert",
            "image_prompt": "meerkats standing on sand",
            "narration": "الميركاتس واقفين على الرمل"}
SPHERE = {"search_query": "cave rock",
          "image_prompt": "a molten sphere floating above mountains",
          "narration": "أصحاب الكهف في الكهف"}

NEGATIVES = ("no text", "no letters", "no people", "no human figures",
             "no surreal or symbolic objects", "no floating spheres")


class PromptContentTests(unittest.TestCase):
    def test_a_cave_scene_names_a_cave_and_rock(self):
        p = I.prompt_for(CAVE, STYLE)
        self.assertIn("cave", p.lower())
        self.assertIn("rock", p.lower())
        for neg in NEGATIVES:
            self.assertIn(neg, p)

    def test_a_symbolic_description_is_dropped_for_the_concrete_subject(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            p = I.prompt_for(SPHERE, STYLE)
        self.assertNotIn("molten", p)
        self.assertNotIn("a molten sphere floating above mountains", p)
        self.assertIn("cave", p.lower())
        self.assertIn("symbolic object", buf.getvalue())

    def test_a_scene_with_no_subject_gets_one_from_its_story(self):
        # مفيش وصف ولا استعلام: الموضوع بيتاخد من حكاية المشهد نفسها
        p = I.prompt_for(NO_SUBJECT, STYLE)
        self.assertIn("market", p.lower(), p)
        for neg in NEGATIVES:
            self.assertIn(neg, p)

    def test_a_scene_with_nothing_at_all_still_gets_a_setting(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            p = I.prompt_for({"narration": ""}, STYLE)
        self.assertIn("no concrete subject", buf.getvalue())
        self.assertIn("stone", p.lower(), p)
        for neg in NEGATIVES:
            self.assertIn(neg, p)

    def test_every_prompt_carries_a_time_of_day(self):
        for scene in (CAVE, NO_SUBJECT, MEERKATS):
            p = I.prompt_for(scene, STYLE)
            self.assertTrue(any(t in p for t in
                                ("at dawn", "at sunset", "at night", "at midday",
                                 "in the morning", "late afternoon")), p)

    def test_an_animal_scene_may_keep_animals_others_may_not(self):
        self.assertNotIn("no animals", I.prompt_for(MEERKATS, STYLE))
        self.assertIn("no animals", I.prompt_for(CAVE, STYLE))

    def test_the_style_is_the_same_for_every_scene_in_a_video(self):
        cfg = {"image_style": "CFGSTYLE"}
        style = I.style_for(None, cfg)
        self.assertEqual(style, I.style_for(None, cfg))
        prompts = [I.prompt_for(s, style, cfg=cfg) for s in (CAVE, NO_SUBJECT, MEERKATS)]
        for p in prompts:
            self.assertIn("CFGSTYLE", p)


class DepictionGuardTests(unittest.TestCase):
    def test_a_prophet_topic_keeps_the_neutral_anchor_and_no_name(self):
        anchor = depiction.safe_anchor("قصة النبي محمد", "story of prophet Muhammad",
                                       [CAVE], {"image_prompt_max": 200},
                                       log=lambda *a: None)
        self.assertEqual(anchor, depiction.neutral_anchor({"image_prompt_max": 200}))
        scene = dict(CAVE, narration="قصة النبي محمد مع أهل الكهف")
        p = I.prompt_for(scene, STYLE, anchor=anchor)
        self.assertNotIn("محمد", p)
        self.assertNotIn("Muhammad", p)
        self.assertTrue(p.startswith(anchor), p)

    def test_a_person_in_the_description_is_replaced_by_the_setting(self):
        scene = {"search_query": "cave rock",
                 "image_prompt": "a man laughing in front of a cave",
                 "narration": "راجل ضحّك الناس"}
        with contextlib.redirect_stdout(io.StringIO()):
            p = I.prompt_for(scene, STYLE)
        self.assertNotIn("a man laughing", p)
        self.assertIn("no people", p)


class LoggingTests(unittest.TestCase):
    def test_the_full_prompt_is_logged_for_every_scene(self):
        p = I.prompt_for(CAVE, STYLE)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            I.log_prompt(0, p, work=None, log=lambda m: print(m))
        self.assertIn("IMAGE prompt scene 1: ", buf.getvalue())
        self.assertIn(p, buf.getvalue())


if __name__ == "__main__":
    unittest.main()
