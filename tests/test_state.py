#!/usr/bin/env python3
"""state.json: التحميل والحفظ الذري، ومطابقة الأعلام مع الملفات الفعلية."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import state
from autovideo.errors import PermanentError


def _write(path, size=12000):
    with open(path, "wb") as f:
        f.write(b"x" * size)


class StateFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "state.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_state_is_empty(self):
        st = state.load(self.path)
        self.assertEqual(st["job"], None)
        self.assertEqual(st["used_topics"], [])

    def test_save_and_load_roundtrip(self):
        state.save({"job": {"title": "t"}, "used_topics": ["a"]}, self.path)
        st = state.load(self.path)
        self.assertEqual(st["job"]["title"], "t")
        self.assertEqual(st["used_topics"], ["a"])

    def test_corrupt_state_is_preserved_and_raises(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        with self.assertRaises(PermanentError):
            state.load(self.path)
        self.assertEqual(open(self.path, encoding="utf-8").read(), "{broken")

    def test_bad_job_shape_raises(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"job": "not-a-dict"}, f)
        with self.assertRaises(PermanentError):
            state.load(self.path)


class IncompleteTests(unittest.TestCase):
    def test_unuploaded_job_is_incomplete(self):
        self.assertTrue(state.is_incomplete({"title": "t"}))

    def test_uploaded_job_is_complete(self):
        self.assertFalse(state.is_incomplete({"uploaded": True}))

    def test_pending_history_is_incomplete(self):
        self.assertTrue(state.is_incomplete({"uploaded": True, "history_pending": True}))

    def test_uncertain_flag_is_incomplete(self):
        self.assertTrue(state.is_incomplete({"uploaded": True, "ig_upload_uncertain": True}))

    def test_ig_upload_uncertain_is_detected(self):
        job = {"uploaded": True, "ig_upload_uncertain": True}
        self.assertTrue(state.has_uncertain_upload(job))
        self.assertTrue(state.is_incomplete(job))

    def test_mid_job_reason_blocks_ig_upload_uncertain(self):
        st = {"run": {"id": "old-run", "finished": False, "stage": "instagram"},
              "job": {"uploaded": True, "ig_upload_uncertain": True}}
        reason = state.mid_job_reason(st, rid="new-run")
        self.assertIn("رفع مش متأكد منه", reason)

    def test_no_job_is_complete(self):
        self.assertFalse(state.is_incomplete(None))
        self.assertFalse(state.is_incomplete({}))

    def test_platform_complete(self):
        self.assertTrue(state.platform_complete({"video_id": "v"}, {"yt": True}))
        self.assertFalse(state.platform_complete({}, {"yt": True}))
        self.assertTrue(state.platform_complete({}, {"ig": False}))


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.logs = []
        self.durations = {}
        self.images = set()
        self._orig_dur = state._dur
        self._orig_img = state._good_image
        state._dur = lambda p: self.durations.get(os.path.basename(p), 0.0)
        state._good_image = lambda p: os.path.basename(p) in self.images

    def tearDown(self):
        state._dur = self._orig_dur
        state._good_image = self._orig_img
        self.tmp.cleanup()

    def _log(self, m):
        self.logs.append(m)

    def _scene_files(self, i, image=True, audio=True, clip=True, clip_dur=5.4):
        if image:
            _write(os.path.join(self.work, "%d.jpg" % i))
            self.images.add("%d.jpg" % i)
        if audio:
            _write(os.path.join(self.work, "%d.mp3" % i), 4000)
            self.durations["%d.mp3" % i] = 5.0
        if clip:
            _write(os.path.join(self.work, "%d.mp4" % i))
            self.durations["%d.mp4" % i] = clip_dur

    def test_half_finished_job_flags_are_fixed(self):
        self._scene_files(0)
        self._scene_files(1, audio=False)
        self._scene_files(2)
        job = {"scenes": [
            {"image": True, "audio": True, "clip": True},
            {"image": True, "audio": True, "clip": True},
            {"image": False, "audio": False, "clip": False},
        ]}
        fixed = state.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                log=self._log)
        self.assertGreater(fixed, 0)
        self.assertFalse(job["scenes"][1]["audio"])
        self.assertFalse(job["scenes"][1]["clip"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "1.mp4")),
                         "clip without audio must be removed")
        self.assertTrue(job["scenes"][2]["image"])
        self.assertTrue(job["scenes"][2]["audio"])
        self.assertTrue(job["scenes"][2]["clip"])
        self.assertTrue(job["scenes"][0]["clip"])
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp4")))

    def test_healthy_job_is_not_touched(self):
        self._scene_files(0)
        self._scene_files(1)
        _write(os.path.join(self.work, "final.mp4"), 200000)
        self.durations["final.mp4"] = 12.0
        job = {"scenes": [
            {"image": True, "audio": True, "clip": True},
            {"image": True, "audio": True, "clip": True},
        ], "final": True, "uploaded": True, "video_id": "abc"}
        fixed = state.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                log=self._log)
        self.assertEqual(fixed, 0, "a complete job must not change: %s" % (self.logs,))
        self.assertTrue(job["final"])
        self.assertTrue(job["uploaded"])
        self.assertEqual(job["video_id"], "abc")
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp4")))

    def test_missing_final_is_flagged_for_rebuild(self):
        self._scene_files(0)
        job = {"scenes": [{"image": True, "audio": True, "clip": True}], "final": True}
        fixed = state.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                log=self._log)
        self.assertFalse(job["final"])
        self.assertGreaterEqual(fixed, 1)

    def test_uploaded_without_platform_id_is_flagged(self):
        job = {"scenes": [], "uploaded": True}
        fixed = state.reconcile(job, self.work, None, log=self._log)
        self.assertFalse(job["uploaded"])
        self.assertEqual(fixed, 1)

    def test_uploaded_with_platform_id_is_kept(self):
        job = {"scenes": [], "uploaded": True, "fb_video_id": "123"}
        fixed = state.reconcile(job, self.work, None, log=self._log)
        self.assertTrue(job["uploaded"])
        self.assertEqual(fixed, 0)

    def test_empty_job_is_safe(self):
        self.assertEqual(state.reconcile(None, self.work), 0)
        self.assertEqual(state.reconcile({}, self.work), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
