#!/usr/bin/env python3
"""حظر تصوير الأنبياء والصحابة: المرساة، الوصف، القواعد، واستعلام البحث."""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.media import depiction as D
from autovideo.media import images as I
from autovideo.media import providers as P
from autovideo.media import stock_pick as S
from autovideo.script import writer


class AnchorTests(unittest.TestCase):
    """موضوع فيه اسم النبي مايدخلش في أي برومبت صورة."""

    def test_a_prophetic_topic_gets_a_neutral_anchor(self):
        logs = []
        anchor = D.safe_anchor("قصة النبي محمد مع الحيوان (Prophet Muhammad and Animal Mercy)",
                               "Prophet Muhammad and Animal Mercy", cfg={}, log=logs.append)
        self.assertEqual(anchor, D.DEFAULT_NEUTRAL_ANCHOR)
        for bad in ("محمد", "النبي", "Prophet", "Muhammad"):
            self.assertNotIn(bad.lower(), anchor.lower())
        self.assertTrue(any("using neutral anchor" in m for m in logs), logs)

    def test_a_safe_topic_keeps_its_subject(self):
        anchor = D.safe_anchor("الأنباط في البتراء (Nabataeans of Petra)",
                               "Nabataeans of Petra", cfg={}, log=lambda m: None)
        self.assertIn("Nabataeans of Petra", anchor)

    def test_the_scene_narration_can_trigger_the_neutral_anchor(self):
        anchor = D.safe_anchor("رحلة في الصحراء (Desert journey)", "Desert journey",
                               scenes=[{"narration": "كان النبي ﷺ يمر بهذا المكان"}],
                               cfg={}, log=lambda m: None)
        self.assertEqual(anchor, D.DEFAULT_NEUTRAL_ANCHOR)

    def test_providers_build_uses_the_neutral_anchor(self):
        out = P.build(cfg={}, work=tempfile.mkdtemp(), scenes=[], topic_en="Prophet Muhammad",
                      topic="النبي محمد")
        self.assertNotIn("Prophet", out["anchor"])
        self.assertEqual(out["anchor"], D.DEFAULT_NEUTRAL_ANCHOR)


class DisputedFigureTests(unittest.TestCase):
    """شخصيات القناة بتعاملها كأنبياء: اسمها مايدخلش في أي برومبت صورة."""

    TOPICS = (
        ("The Dam of Dhu al-Qarnayn", "Dhu al-Qarnayn"),
        ("حكمة لقمان (Luqman the Wise)", "لقمان"),
        ("The People of the Cave", "People of the Cave"),
        ("أصحاب الكهف", "أصحاب الكهف"),
        ("The Queen of Sheba", "Queen of Sheba"),
        ("Talut and Jalut", "Talut"),
        ("Harut and Marut", "Harut"),
        ("أصحاب الفيل (People of the Elephant)", "أصحاب الفيل"),
        ("The Believer of Ya-Sin", "Believer of Ya-Sin"),
        ("الخضر عند البحر (al-Khidr by the sea)", "الخضر"),
    )

    def test_each_figure_gets_the_neutral_anchor(self):
        for topic, term in self.TOPICS:
            with self.subTest(topic=topic):
                logs = []
                anchor = D.safe_anchor(topic, topic, cfg={}, log=logs.append)
                self.assertEqual(anchor, D.DEFAULT_NEUTRAL_ANCHOR)
                self.assertNotIn(term.lower(), anchor.lower())
                self.assertTrue(any("using neutral anchor" in m for m in logs), logs)

    def test_the_log_names_the_matched_term(self):
        logs = []
        D.safe_anchor("The Dam of Dhu al-Qarnayn", "", cfg={}, log=logs.append)
        self.assertTrue(any("Dhu al-Qarnayn" in m for m in logs), logs)

    def test_historical_places_keep_their_topic(self):
        for topic in ("The Library of Alexandria", "The Battle of Badr"):
            with self.subTest(topic=topic):
                anchor = D.safe_anchor(topic, topic, cfg={}, log=lambda m: None)
                self.assertIn(topic, anchor)
                self.assertNotEqual(anchor, D.DEFAULT_NEUTRAL_ANCHOR)

    def test_ordinary_words_do_not_trigger_it(self):
        # «a lot of sand» مش «Lot»، و«primary colours» مش «Mary»
        for text in ("a lot of sand", "primary colours in the sky",
                     "a manuscript on a wooden table"):
            with self.subTest(text=text):
                self.assertEqual(D.sacred_term(text), "")


class DescriptionTests(unittest.TestCase):
    """وصف المشهد: مفيش أسماء مقدسة، ومفيش أشخاص خالص."""

    def test_a_name_is_stripped_from_the_description(self):
        logs = []
        got = D.safe_description({"image_prompt": "Prophet Muhammad walking in a market"},
                                 cfg={}, log=logs.append)
        self.assertNotIn("Prophet", got)
        self.assertNotIn("Muhammad", got)

    def test_a_person_in_the_description_is_replaced_with_the_setting(self):
        logs = []
        scene = {"image_prompt": "a person gently petting a stray cat",
                 "search_query": "old stone courtyard"}
        got = D.safe_description(scene, cfg={}, log=logs.append)
        self.assertEqual(got, "old stone courtyard")
        self.assertTrue(any("mentions a person" in m for m in logs), logs)

    def test_without_a_safe_query_it_falls_back_to_the_neutral_setting(self):
        got = D.safe_description({"image_prompt": "a man holding a sword"}, cfg={},
                                 log=lambda m: None)
        self.assertEqual(got, D.DEFAULT_NEUTRAL_ANCHOR)


class HardRuleTests(unittest.TestCase):
    def test_the_prompt_carries_no_people_and_no_prophets(self):
        p = I.prompt_for({"image_prompt": "old stone town at dawn"}, "STYLE")
        for rule in ("no people", "no human figures",
                     "no depiction of any prophet, companion or angel"):
            self.assertIn(rule, p)

    def test_a_scene_about_a_person_never_reaches_the_prompt(self):
        with contextlib.redirect_stdout(io.StringIO()):
            p = I.prompt_for({"image_prompt": "a person gently petting a stray cat",
                              "search_query": "stone courtyard with a well"}, "STYLE")
        self.assertNotIn("person", p.lower())
        self.assertIn("stone courtyard with a well", p)


class QueryTests(unittest.TestCase):
    """استعلام البحث برضه مايحملش اسم نبي ولا شخص."""

    def test_a_sacred_query_is_cleaned(self):
        with contextlib.redirect_stdout(io.StringIO()):
            q = I._search_query({"search_query": "Prophet Muhammad mosque"})
        self.assertNotIn("Prophet", q)
        self.assertNotIn("Muhammad", q)

    def test_a_people_query_becomes_a_setting(self):
        with contextlib.redirect_stdout(io.StringIO()):
            q = I._search_query({"search_query": "men praying", "image_prompt": "old mosque wall"})
        self.assertNotIn("men", q.lower())

    def test_the_stock_picker_never_searches_a_prophetic_name(self):
        asked = []

        def fake_search(key, q, n=30):
            asked.append(q)
            return []

        with mock.patch.object(S, "_search", fake_search), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"):
            S._pick_pixabay({"pixabay_key": "k"}, "m", tempfile.mkdtemp(),
                            "Prophet Muhammad and Animal Mercy", "desert dunes",
                            os.path.join(tempfile.mkdtemp(), "0_src.mp4"),
                            log=lambda *a: None, used=[], min_secs=5.0, index=0)
        self.assertTrue(asked)
        for q in asked:
            self.assertNotIn("prophet", q.lower())
            self.assertNotIn("muhammad", q.lower())


class WriterInstructionTests(unittest.TestCase):
    def test_the_schema_forbids_people_and_sacred_names(self):
        p = writer.script_prompt("head", "topic", 3, 50, "قصة", "")
        self.assertIn("NO PEOPLE AT ALL", p)
        self.assertIn("Never a person", p)

    def test_every_scene_must_name_a_place_or_an_object(self):
        # مشهد فقد الشخص لازم يبقى فيه حاجة محددة ترسمها الصورة
        p = writer.script_prompt("head", "topic", 3, 50, "قصة", "")
        self.assertIn("كل مشهد لازم يذكر مكانا أو شيئا ملموسا", p)
