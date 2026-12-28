#!/usr/bin/env python3
"""سجل الكاروسيل الدايم: المعرّفات، وساعة السلوت اللي الـWorker بعتها."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import state_commit


class CarouselRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = os.path.join(self.tmp.name, "carousel_result.json")
        self.event = os.path.join(self.tmp.name, "event.json")
        self._saved = {k: os.environ.get(k) for k in
                       ("CAROUSEL_RESULT_FILE", "GITHUB_EVENT_PATH", "SLOT_HOUR")}
        self.addCleanup(self._restore)
        os.environ["CAROUSEL_RESULT_FILE"] = self.src
        os.environ["GITHUB_EVENT_PATH"] = self.event
        os.environ.pop("SLOT_HOUR", None)

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _event(self, inputs):
        with open(self.event, "w", encoding="utf-8") as f:
            json.dump({"inputs": inputs}, f, ensure_ascii=False)

    def _result(self, line, publish=None, already=None):
        with open(self.src, "w", encoding="utf-8") as f:
            json.dump({"line": line, "publish": publish or {},
                       "already_published": already, "slides": [1, 2, 3]},
                      f, ensure_ascii=False)

    def _save(self):
        rel = state_commit.save_carousel_result(base=self.tmp.name, log=lambda *_: None)
        self.assertTrue(rel, "السجل مااتكتبش")
        with open(os.path.join(self.tmp.name, rel), encoding="utf-8") as f:
            return rel, json.load(f)

    # ---------- ساعة السلوت ----------

    def test_the_slot_comes_from_the_dispatch_input(self):
        self._event({"pipeline": "carousel", "slot_hour": "05"})
        self._result("RESULT: CAROUSEL PUBLISHED - 1_2 - https://x/2")
        _rel, rec = self._save()
        self.assertEqual(rec["slot"], "05")

    def test_no_slot_input_is_recorded_as_null(self):
        self._event({"pipeline": "carousel"})
        self._result("RESULT: CAROUSEL PUBLISHED - 1_2 - https://x/2")
        _rel, rec = self._save()
        self.assertIsNone(rec["slot"], "مفيش تخمين من وقت التشغيل")

    def test_a_missing_event_file_is_not_a_crash(self):
        os.environ.pop("GITHUB_EVENT_PATH", None)
        self._result("RESULT: CAROUSEL PUBLISHED - 1_2 - https://x/2")
        _rel, rec = self._save()
        self.assertIsNone(rec["slot"])

    def test_a_broken_event_file_is_not_a_crash(self):
        with open(self.event, "w", encoding="utf-8") as f:
            f.write("{not json")
        self._result("RESULT: CAROUSEL PUBLISHED - 1_2 - https://x/2")
        _rel, rec = self._save()
        self.assertIsNone(rec["slot"])

    # ---------- المعرّفات ----------

    def test_the_ids_and_the_line_are_recorded(self):
        self._event({"slot_hour": "22"})
        self._result(
            "RESULT: CAROUSEL PUBLISHED - 1501302406393224_122119863429558307 - "
            "https://www.facebook.com/1501302406393224/posts/122119863429558307"
            " | IG ok=True id=18661142602020190 err=-",
            publish={"post_id": "122119863429558307",
                     "permalink": "https://www.facebook.com/1501302406393224/posts/122119863429558307"})
        rel, rec = self._save()
        self.assertTrue(rel.startswith("carousel/"))
        self.assertEqual(rec["post_id"], "122119863429558307")
        self.assertEqual(rec["media_id"], "18661142602020190")
        self.assertEqual(rec["slides"], 3)
        self.assertIn("CAROUSEL PUBLISHED", rec["line"])

    def test_an_already_published_post_keeps_its_id(self):
        self._event({"slot_hour": "17"})
        self._result("RESULT: CAROUSEL ALREADY PUBLISHED - 1_2 - https://x/2",
                     already={"id": "1_2", "permalink_url": "https://x/2"})
        _rel, rec = self._save()
        self.assertEqual(rec["post_id"], "1_2")
        self.assertTrue(rec["already_published"])
        self.assertEqual(rec["slot"], "17")

    # ---------- الحالات اللي مالهاش سجل ----------

    def test_no_result_file_writes_nothing(self):
        self.assertIsNone(
            state_commit.save_carousel_result(base=self.tmp.name, log=lambda *_: None))
        self.assertFalse(os.path.isdir(os.path.join(self.tmp.name, "carousel")))

    def test_a_broken_result_file_writes_nothing(self):
        with open(self.src, "w", encoding="utf-8") as f:
            f.write("nope")
        self.assertIsNone(
            state_commit.save_carousel_result(base=self.tmp.name, log=lambda *_: None))


if __name__ == "__main__":
    unittest.main()
