#!/usr/bin/env python3
"""pipeline/job.py: إنشاء المهمة، منع التكرار، وإعادة الإنتاج من السجل."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo import history
from autovideo.errors import PermanentError
from autovideo.pipeline import job as J

SCRIPT = {"topic": "ألغاز البحر (Sea mysteries)", "title": "ألغاز البحر (٥ حقائق غريبة تحت الماء) | معلومات",
          "thumb_text": "نص الغلاف", "description": "وصف",
          "tags": ["بحر"], "hashtags": ["#بحر"],
          "scenes": [{"chapter": "أ", "narration": "مشهد أول",
                      "image_prompt": "a sea", "search_query": "sea"},
                     {"chapter": "ب", "narration": "مشهد تاني",
                      "image_prompt": "a boat", "search_query": "boat"}]}


class JobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = []
        self._orig_hist = history.HIST_FILE
        self._orig_custom = J.config.CUSTOM_FILE
        history.HIST_FILE = os.path.join(self.tmp.name, "history.json")
        J.config.CUSTOM_FILE = os.path.join(self.tmp.name, "custom_settings.json")
        self.state = {}
        self.cfg = {"scenes": 2, "words": 60, "proofread": False}

    def tearDown(self):
        history.HIST_FILE = self._orig_hist
        J.config.CUSTOM_FILE = self._orig_custom
        self.tmp.cleanup()

    def save(self, st):
        self.saved.append(json.loads(json.dumps(st)))

    def gem(self, prompt):
        return dict(SCRIPT)

    def test_manual_topic_builds_a_job(self):
        custom = {"topic": "ألغاز البحر", "scenes": 2, "minutes": 1,
                  "upload_yt": True, "upload_facebook": True, "save_local": True}
        job = J.new_job(self.state, self.save, custom=custom, cfg=self.cfg,
                        gemini_fn=self.gem)
        self.assertEqual(job["topic"], SCRIPT["topic"])
        self.assertEqual(job["topic_en"], "Sea mysteries")
        self.assertEqual(len(job["scenes"]), 2)
        self.assertFalse(job["scenes"][0]["image"])
        self.assertEqual(job["required_uploads"],
                         {"yt": True, "fb": True, "tt": False, "ig": False})
        self.assertTrue(job["save_local_required"])
        self.assertEqual(self.state["job"], job)
        self.assertTrue(self.saved, "the state is saved once the job exists")

    def test_incomplete_previous_job_blocks_a_new_one(self):
        self.state["job"] = {"uploaded": False, "scenes": []}
        with self.assertRaises(PermanentError):
            J.new_job(self.state, self.save, custom={"topic": "x"}, cfg=self.cfg,
                      gemini_fn=self.gem)

    def test_repeated_topic_is_asked_again(self):
        answers = [dict(SCRIPT), dict(SCRIPT, topic="موضوع جديد (New topic)")]
        def gem(prompt):
            # أول نداءين لكتابة السكربت؛ النداءات اللي بعدها (تدقيق/تدقيق لغوي)
            # بترجع نفس السكربت عشان الاختبار يفضل عن التكرار مش عن الشكل
            return answers.pop(0) if answers else dict(SCRIPT)
        Path(history.HIST_FILE).write_text(
            json.dumps([{"id": 1, "topic": SCRIPT["topic"]}], ensure_ascii=False),
            encoding="utf-8")
        job = J.new_job(self.state, self.save,
                        custom={"scenes": 2, "upload_yt": True}, cfg=self.cfg,
                        gemini_fn=gem)
        self.assertEqual(job["topic"], "موضوع جديد (New topic)")

    def test_redo_rebuilds_from_history_and_clears_ids(self):
        Path(history.HIST_FILE).write_text(json.dumps([{
            "id": 77, "topic": "موضوع قديم", "title": "عنوان قديم",
            "job": {"topic": "موضوع قديم", "title": "عنوان قديم",
                    "scenes": [{"narration": "م", "image_prompt": "p",
                                "image": True, "audio": True, "clip": True}]}}],
            ensure_ascii=False), encoding="utf-8")
        custom = {"redo_id": 77, "upload_yt": True, "upload_instagram": True}
        job = J.new_job(self.state, self.save, custom=custom, cfg=self.cfg,
                        gemini_fn=self.gem)
        self.assertEqual(job["redo_of"], 77)
        self.assertFalse(job["scenes"][0]["image"])
        self.assertFalse(job["final"])
        self.assertTrue(job["required_uploads"]["ig"], "ig is added only when requested")
        self.assertIsNone(job["hist_id"])
        self.assertNotIn("redo_id", json.loads(
            Path(J.config.CUSTOM_FILE).read_text(encoding="utf-8")))

    def test_delivery_policy_fills_missing_required(self):
        job = {}
        req = J.delivery_policy(job, {"upload_yt": True, "upload_facebook": False,
                                      "upload_tiktok": True, "upload_instagram": False,
                                      "save_local": False})
        self.assertEqual(req, {"yt": True, "fb": False, "tt": True, "ig": False})
        self.assertFalse(job["save_local_required"])

    def test_writer_prompt_asks_for_diacritics_by_position(self):
        """التشكيل بيتكتب حسب موقع الكلمة، مش حركة ثابتة لكل كلمة."""
        prompts = []

        def gem(prompt):
            prompts.append(prompt)
            return dict(SCRIPT)
        J.new_job(self.state, self.save, custom={"scenes": 2}, cfg=self.cfg,
                  gemini_fn=gem)
        self.assertTrue(prompts)
        self.assertIn("التشكيل لازم يطابق موقع الكلمة", prompts[0])
        self.assertIn("مَشَقَّة", prompts[0])

    def test_minutes_from_schedule_only_under_cron(self):
        Path(os.path.join(self.tmp.name, "schedule.json")).write_text(
            json.dumps({"days": {"0": {"mins": 7}, "1": {"mins": 7}, "2": {"mins": 7},
                                 "3": {"mins": 7}, "4": {"mins": 7}, "5": {"mins": 7},
                                 "6": {"mins": 7}}}), encoding="utf-8")
        orig_base = J.config.BASE
        J.config.BASE = self.tmp.name
        try:
            os.environ.pop("AV_SCHED", None)
            self.assertEqual(J.minutes({"minutes": 3}, {}), 3)
            os.environ["AV_SCHED"] = "1"
            self.assertEqual(J.minutes({"minutes": 3}, {}), 7.0)
        finally:
            os.environ.pop("AV_SCHED", None)
            J.config.BASE = orig_base


if __name__ == "__main__":
    unittest.main(verbosity=2)

class ScriptRetryTests(unittest.TestCase):
    """سكربت قصير بعد التدقيق بيعيد الكتابة كاملة، والأحسن بنسبة الملء بيكمل."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = []
        self._orig_hist = history.HIST_FILE
        self._orig_custom = J.config.CUSTOM_FILE
        history.HIST_FILE = os.path.join(self.tmp.name, "history.json")
        J.config.CUSTOM_FILE = os.path.join(self.tmp.name, "custom_settings.json")
        self.state = {}
        self.cfg = {"scenes": 2, "words": 60, "proofread": False}
        self.script_calls = 0

    def tearDown(self):
        history.HIST_FILE = self._orig_hist
        J.config.CUSTOM_FILE = self._orig_custom
        self.tmp.cleanup()

    def save(self, st):
        self.saved.append(json.loads(json.dumps(st)))

    @staticmethod
    def _script(words):
        return {"topic": "موضوع (Topic)", "title": "ألغاز البحر (٥ حقائق غريبة تحت الماء) | معلومات", "description": "وصف",
                "scenes": [{"chapter": "أ", "narration": " ".join(["كلمة"] * words),
                            "image_prompt": "a", "search_query": "a"} for _ in range(2)]}

    def _gem(self, scripts):
        """كل نداء كتابة بياخد السكربت اللي بعده، وباقي النداءات سكربت طويل."""
        long_script = self._script(80)

        def gem(prompt):
            if "مشهدا، كل مشهد حوالي" in prompt:
                self.script_calls += 1
                if scripts:
                    return json.loads(json.dumps(scripts.pop(0)))
            return json.loads(json.dumps(long_script))
        return gem

    def _new(self, cfg, gem, shrink=0.0):
        """بيدخل shrink ثابت بدل نداء التدقيق الحقيقي، عشان الاختبار يبقى عن
        إعادة الكتابة مش عن شكل رد التدقيق."""
        def fake_fact(data, *a, **k):
            data["fact_check_shrink"] = shrink
            return data
        with mock.patch.object(J.factcheck, "fact_check", fake_fact):
            return J.new_job(self.state, self.save,
                             custom={"topic": "ألغاز البحر", "scenes": 2, "minutes": 1},
                             cfg=cfg, gemini_fn=gem)

    def test_short_script_triggers_a_retry_and_the_better_one_wins(self):
        cfg = dict(self.cfg, script_retries=1)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            job = self._new(cfg, self._gem([self._script(3), self._script(80)]), shrink=0.25)
        text = out.getvalue()
        self.assertEqual(self.script_calls, 2)
        self.assertIn("SCRIPT RETRY 1:", text)
        self.assertIn("writing again", text)
        self.assertIn("keeping the retry", text)
        self.assertEqual(len(job["scenes"][0]["narration"].split()), 80)

    def test_two_short_attempts_still_stop_the_build(self):
        cfg = dict(self.cfg, script_retries=1)
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(PermanentError):
                self._new(cfg, self._gem([self._script(3), self._script(4)]), shrink=0.25)
        self.assertEqual(self.script_calls, 2, "محاولة إعادة واحدة بس")

    def test_retry_count_is_configurable(self):
        cfg = dict(self.cfg, script_retries=2)
        with contextlib.redirect_stdout(io.StringIO()):
            job = self._new(cfg, self._gem([self._script(3), self._script(4),
                                            self._script(80)]), shrink=0.25)
        self.assertEqual(self.script_calls, 3)
        self.assertEqual(len(job["scenes"][0]["narration"].split()), 80)

    def test_zero_retries_means_one_write(self):
        cfg = dict(self.cfg, script_retries=0)
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(PermanentError):
                self._new(cfg, self._gem([self._script(3)]), shrink=0.25)
        self.assertEqual(self.script_calls, 1)
