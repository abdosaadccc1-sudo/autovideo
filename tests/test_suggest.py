#!/usr/bin/env python3
"""script/suggest.py: اقتراحات بحث الناس كمصدر للموضوع، وحدودها.

التركيز على حاجتين: إن الاقتراح بيتنضف فعلًا (فتاوى/تكرار/طول)، وإن أي فشل
شبكة بيرجع "" والنص القديم يفضل زي ما هو.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo import history
from autovideo.pipeline import job as J
from autovideo.script import suggest

SCRIPT = {"topic": "ألغاز البحر (Sea mysteries)", "title": "أسرار الكون (٥ حقائق مذهلة عن الفضاء) | معلومات",
          "thumb_text": "نص الغلاف", "description": "وصف",
          "tags": ["بحر"], "hashtags": ["#بحر"],
          "scenes": [{"chapter": "أ", "narration": "مشهد أول",
                      "image_prompt": "a sea", "search_query": "sea"},
                     {"chapter": "ب", "narration": "مشهد تاني",
                      "image_prompt": "a boat", "search_query": "boat"}]}


class _Resp:
    """رد وهمي: بس read() اللي بنستخدمه."""

    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FetchTests(unittest.TestCase):
    def setUp(self):
        # helpers بيقفل البحث؛ الاختبارات دي بتختبر النداء نفسه فالبتفتحه.
        self._env = os.environ.pop("AV_NO_TOPIC_SEARCH", None)

    def tearDown(self):
        if self._env is not None:
            os.environ["AV_NO_TOPIC_SEARCH"] = self._env

    def test_off_switch_stops_the_call(self):
        calls = []
        os.environ["AV_NO_TOPIC_SEARCH"] = "1"
        try:
            got = suggest.fetch("قصص الأنبياء",
                                opener=lambda url, timeout=0: calls.append(url))
        finally:
            os.environ.pop("AV_NO_TOPIC_SEARCH", None)
        self.assertEqual(got, [])
        self.assertEqual(calls, [])

    def test_parses_the_search_suggestions(self):
        body = json.dumps(["قصص الأنبياء", ["قصص الأنبياء كاملة", "قصص الأنبياء يوسف"]],
                          ensure_ascii=False).encode("utf-8")
        got = suggest.fetch("قصص الأنبياء", opener=lambda url, timeout=0: _Resp(body))
        self.assertEqual(got, ["قصص الأنبياء كاملة", "قصص الأنبياء يوسف"])

    def test_network_error_returns_empty(self):
        def boom(url, timeout=0):
            raise OSError("no network")
        self.assertEqual(suggest.fetch("قصص الأنبياء", opener=boom), [])

    def test_garbage_answer_returns_empty(self):
        for body in (b"<html>nope</html>", b'{"a": 1}', b'["x"]', b'["x", "y"]'):
            self.assertEqual(
                suggest.fetch("x", opener=lambda url, timeout=0, b=body: _Resp(b)), [])

    def test_empty_seed_makes_no_call(self):
        calls = []

        def opener(url, timeout=0):
            calls.append(url)
            return _Resp(b'["x", []]')
        self.assertEqual(suggest.fetch("   ", opener=opener), [])
        self.assertEqual(calls, [])


class CleanTests(unittest.TestCase):
    def test_drops_fatwa_and_dispute_queries(self):
        items = ["هل يجوز صيام يوم الجمعة", "حكم الطلاق في الإسلام",
                 "قصص الأنبياء كاملة"]
        self.assertEqual(suggest.clean(items), ["قصص الأنبياء كاملة"])

    def test_does_not_mistake_itlaq_for_talaq(self):
        self.assertFalse(suggest.blocked("إطلاق سراح الأسرى في التاريخ"))
        self.assertTrue(suggest.blocked("الطلاق في الإسلام"))

    def test_drops_long_and_chatty_items(self):
        items = ["قصة", "ا" * (suggest.MAX_CHARS + 5),
                 " ".join(["كلمة"] * (suggest.MAX_WORDS + 2)),
                 "قصص الأنبياء كاملة"]
        self.assertEqual(suggest.clean(items), ["قصص الأنبياء كاملة"])

    def test_dedupes_and_caps(self):
        items = ["قصص الأنبياء كاملة", "قصص الانبياء كاملة",
                 "قصص الأنبياء يوسف", "قصص الأنبياء موسى", "قصص الأنبياء عيسى"]
        got = suggest.clean(items)
        self.assertEqual(len(got), suggest.MAX_ITEMS)
        self.assertEqual(got[0], "قصص الأنبياء كاملة")
        self.assertNotIn("قصص الانبياء كاملة", got)

    def test_drops_topics_used_before(self):
        items = ["قصص الأنبياء كاملة", "قصص الأنبياء يوسف"]
        self.assertEqual(suggest.clean(items, used=["قصص الأنبياء كاملة"]),
                         ["قصص الأنبياء يوسف"])


class HintTests(unittest.TestCase):
    def test_hint_joins_what_survives(self):
        got = suggest.hint("قصص الأنبياء", fetch_fn=lambda area: [
            "قصص الأنبياء كاملة", "هل يجوز كذا", "قصص الأنبياء يوسف"])
        self.assertEqual(got, "قصص الأنبياء كاملة، قصص الأنبياء يوسف")

    def test_hint_is_empty_when_fetch_raises(self):
        def boom(area):
            raise RuntimeError("boom")
        self.assertEqual(suggest.hint("قصص الأنبياء", fetch_fn=boom), "")

    def test_hint_is_empty_when_nothing_is_usable(self):
        self.assertEqual(
            suggest.hint("قصص الأنبياء", fetch_fn=lambda area: ["هل يجوز كذا"]), "")

    def test_hint_is_empty_without_an_area(self):
        self.assertEqual(suggest.hint("", fetch_fn=lambda area: ["x"]), "")


class JobWiringTests(unittest.TestCase):
    """السطر اللي بيروح للكاتب: بيزود إشارة البحث، وبيرجع زي ما هو لو مفيش."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_hist = history.HIST_FILE
        self._orig_custom = J.config.CUSTOM_FILE
        history.HIST_FILE = os.path.join(self.tmp.name, "history.json")
        J.config.CUSTOM_FILE = os.path.join(self.tmp.name, "custom_settings.json")
        self.prompts = []

    def tearDown(self):
        history.HIST_FILE = self._orig_hist
        J.config.CUSTOM_FILE = self._orig_custom
        self.tmp.cleanup()

    def _run(self, cfg=None):
        def gem(prompt):
            self.prompts.append(prompt)
            return dict(SCRIPT)
        cfg = cfg or {"scenes": 2, "words": 60, "proofread": False}
        return J.new_job({}, lambda st: None, custom={"scenes": 2}, cfg=cfg,
                         gemini_fn=gem)

    def test_hint_reaches_the_writer_prompt(self):
        with mock.patch.object(J.suggest, "hint", return_value="قصص الأنبياء كاملة"):
            self._run()
        self.assertTrue(self.prompts)
        self.assertIn("قصص الأنبياء كاملة", self.prompts[0])

    def test_no_hint_leaves_the_line_as_it_was(self):
        with mock.patch.object(J.suggest, "hint", return_value=""):
            self._run()
        self.assertTrue(self.prompts)
        self.assertNotIn("مواضيع الناس بتدوّر عليها", self.prompts[0])
        self.assertIn("المجال المقترح هذه المرة", self.prompts[0])

    def test_switch_off_skips_the_lookup(self):
        with mock.patch.object(J.suggest, "hint") as hint:
            self._run(cfg={"scenes": 2, "words": 60, "proofread": False,
                           "topics_from_search": "0"})
        hint.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
