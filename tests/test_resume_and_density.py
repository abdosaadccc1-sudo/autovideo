#!/usr/bin/env python3
"""مهمة عالقة في state.json، وعدد المشاهد من ثواني المشهد، والمواضيع المحاولة."""
import os
import tempfile
import time
import unittest

import helpers  # noqa: F401

from autovideo import config
from autovideo.pipeline import build, job
from autovideo.script import topics


class DiscardStaleJobTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self._orig = (config.BASE, config.CFG)
        config.BASE = self.work
        config.CFG = {}
        for name in ("0.jpg", "final.mp4"):
            with open(os.path.join(self.work, name), "w") as f:
                f.write("x")

    def tearDown(self):
        (config.BASE, config.CFG) = self._orig
        self.tmp.cleanup()

    def state(self, **job):
        return {"job": dict(job)}

    def test_recent_job_is_kept(self):
        st = self.state(started_at=time.time(), attempts=1, topic="t")
        self.assertFalse(build._discard_stale_job(st, self.work))
        self.assertTrue(st.get("job"))
        self.assertTrue(os.path.exists(os.path.join(self.work, "final.mp4")))

    def test_old_job_is_discarded_and_work_wiped(self):
        st = self.state(started_at=time.time() - 7 * 3600, attempts=1, topic="t")
        self.assertTrue(build._discard_stale_job(st, self.work))
        self.assertIsNone(st["job"])
        self.assertEqual(os.listdir(self.work), [])

    def test_too_many_attempts_is_discarded(self):
        st = self.state(started_at=time.time(), attempts=3, topic="t")
        self.assertTrue(build._discard_stale_job(st, self.work))

    def test_uploaded_job_is_never_discarded(self):
        st = self.state(started_at=time.time() - 99 * 3600, attempts=9,
                        uploaded=True)
        self.assertFalse(build._discard_stale_job(st, self.work))

    def test_no_job_is_a_no_op(self):
        self.assertFalse(build._discard_stale_job({}, self.work))


class SceneDensityTests(unittest.TestCase):
    def test_derives_scene_count_from_words_per_scene(self):
        # الافتراضي دلوقتي: كلمات المشهد (24) هي اللي تحدد عدده
        self.assertEqual(job.scenes_for(6, {}), 25)          # 600 كلمة / 24
        self.assertEqual(job.scenes_for(6, {"words_per_scene": 18}), 34)
        self.assertEqual(job.scenes_for(3, {"words_per_scene": 24}), 13)

    def test_scene_secs_still_drives_the_count_when_asked(self):
        self.assertEqual(job.scenes_for(6, {"scene_secs": 11, "words_per_scene": 0}), 33)
        self.assertEqual(job.scenes_for(6, {"scene_secs": 10, "words_per_scene": 0}), 36)
        self.assertEqual(job.scenes_for(3, {"scene_secs": 11, "words_per_scene": 0}), 16)

    def test_hard_cap_protects_against_bad_config(self):
        self.assertEqual(job.scenes_for(60, {"scene_secs": 1, "max_scenes": 40}), 40)

    def test_falls_back_when_minutes_are_missing(self):
        self.assertEqual(job.scenes_for(None, {"scenes": 15}), 15)
        self.assertEqual(job.scenes_for(0, {"scenes": 12}), 12)


class AttemptedTopicsTests(unittest.TestCase):
    def test_records_and_dedupes_normalised_topics(self):
        st = {}
        topics.record_attempt(st, "نخل مدينة دجال")
        topics.record_attempt(st, "نخل مدينه دجال")
        self.assertEqual(len(st["attempted_topics"]), 1)

    def test_keeps_only_the_last_sixty(self):
        st = {}
        for i in range(80):
            topics.record_attempt(st, "موضوع رقم %d" % i)
        self.assertEqual(len(st["attempted_topics"]), 60)

    def test_empty_topic_is_ignored(self):
        st = {}
        topics.record_attempt(st, "   ")
        self.assertNotIn("attempted_topics", st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
