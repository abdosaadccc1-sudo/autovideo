#!/usr/bin/env python3
"""pipeline/scenes.py: التوازي، والحفظ بعد كل مشهد، وكشف الناقص."""
import os
import tempfile
import threading
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import scenes


class ParallelPhaseTests(unittest.TestCase):
    def setUp(self):
        self.saved = []
        self.job = {"scenes": [{"image": False}, {"image": False}, {"image": True}]}

    def save(self, st):
        self.saved.append(dict(st))

    def test_only_pending_scenes_run_and_each_is_saved(self):
        ran = []
        done = scenes.parallel_phase(self.job, "image", lambda i: ran.append(i), 2,
                                     self.job, self.save)
        self.assertEqual(done, 2)
        self.assertEqual(sorted(ran), [0, 1])
        self.assertTrue(self.job["scenes"][0]["image"])
        self.assertTrue(self.job["scenes"][1]["image"])
        self.assertEqual(len(self.saved), 2, "state is saved after every finished scene")

    def test_a_failing_scene_does_not_stop_the_others(self):
        def work(i):
            if i == 0:
                raise RuntimeError("boom")
        done = scenes.parallel_phase(self.job, "image", work, 2, self.job, self.save)
        self.assertEqual(done, 1)
        self.assertFalse(self.job["scenes"][0]["image"])
        self.assertTrue(self.job["scenes"][1]["image"])

    def test_nothing_to_do_returns_zero(self):
        job = {"scenes": [{"image": True}]}
        self.assertEqual(scenes.parallel_phase(job, "image", lambda i: None, 2, job, self.save), 0)


class MissingScenesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_flags_without_files_are_missing(self):
        job = {"scenes": [{"image": True, "audio": True, "clip": True}]}
        self.assertEqual(scenes.missing_scenes(job, self.work), ["1:image", "1:audio", "1:clip"])
        self.assertFalse(scenes.all_scenes_ready(job, self.work))

    def test_files_with_flags_are_ready(self):
        job = {"scenes": [{"image": True, "audio": True, "clip": True}]}
        for ext in ("jpg", "mp3", "mp4"):
            open(os.path.join(self.work, "0." + ext), "wb").write(b"x")
        self.assertEqual(scenes.missing_scenes(job, self.work), [])
        self.assertTrue(scenes.all_scenes_ready(job, self.work))


if __name__ == "__main__":
    unittest.main(verbosity=2)
