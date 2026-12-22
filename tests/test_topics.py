#!/usr/bin/env python3
"""script/topics.py: المجالات الافتراضية والملف الاختياري."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.script import topics


class TopicAreasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_is_the_islamic_list_in_order(self):
        areas = topics.topic_areas(self.path)  # الملف مش موجود
        self.assertEqual(areas, topics.DEFAULT_TOPIC_AREAS)
        self.assertEqual(areas[0], "قصص الأنبياء")
        self.assertEqual(areas[-1], "أحكام ومعاملات يومية")
        self.assertEqual(len(areas), 15)

    def test_file_overrides_the_default(self):
        Path(self.path).write_text(json.dumps(["قصص الأنبياء", "فقه الصيام"], ensure_ascii=False),
                                   encoding="utf-8")
        self.assertEqual(topics.topic_areas(self.path), ["قصص الأنبياء", "فقه الصيام"])

    def test_empty_file_falls_back(self):
        Path(self.path).write_text("[]", encoding="utf-8")
        self.assertEqual(topics.topic_areas(self.path), topics.DEFAULT_TOPIC_AREAS)

    def test_not_a_list_of_strings_falls_back(self):
        for bad in ('{"areas": ["x"]}', "[1, 2, 3]", '["", "   "]', "not json at all"):
            Path(self.path).write_text(bad, encoding="utf-8")
            self.assertEqual(topics.topic_areas(self.path), topics.DEFAULT_TOPIC_AREAS, bad)

    def test_mixed_list_keeps_only_strings(self):
        Path(self.path).write_text(json.dumps(["قصص الأنبياء", 5, "", "  ", "السيرة النبوية"],
                                              ensure_ascii=False), encoding="utf-8")
        self.assertEqual(topics.topic_areas(self.path), ["قصص الأنبياء", "السيرة النبوية"])

    def test_pick_area_uses_the_file(self):
        Path(self.path).write_text(json.dumps(["مجال واحد فقط"], ensure_ascii=False),
                                   encoding="utf-8")
        state = {}
        self.assertEqual(topics.pick_area(state, path=self.path), "مجال واحد فقط")
        self.assertEqual(state["recent_areas"], ["مجال واحد فقط"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
