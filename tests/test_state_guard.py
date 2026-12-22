#!/usr/bin/env python3
"""اختبارات state_guard.reconcile: مطابقة state.json مع الملفات الفعلية.

الحالة المهمة: مهمة نصف مكتملة (بعض المشاهد جاهزة، بعضها لأ، والفيديو
النهائي لسه ما اتعملش). الاختبار بيتأكد إن الأعلام بتتصحح، الكليب التالف
بيتمسح، وإن المهمة السليمة ما بتتلمسش خالص.

Run from the project directory:
    python tests/test_state_guard.py
    python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import state_guard


def _write(path, size=12000):
    with open(path, "wb") as f:
        f.write(b"x" * size)


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.logs = []

        self.durations = {}
        self.images = set()

        self._orig_dur = state_guard._dur
        self._orig_img = state_guard._good_image
        state_guard._dur = lambda p: self.durations.get(os.path.basename(p), 0.0)
        state_guard._good_image = lambda p: os.path.basename(p) in self.images

    def tearDown(self):
        state_guard._dur = self._orig_dur
        state_guard._good_image = self._orig_img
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
        # المشهد 0 جاهز تمامًا
        self._scene_files(0)
        # المشهد 1: الصورة والكليب موجودين، الصوت ضايع، والأعلام بتقول كله تمام
        self._scene_files(1, audio=False)
        # المشهد 2: الملفات كلها موجودة، والأعلام بتقول لسه ما اتعملش
        self._scene_files(2)

        job = {"scenes": [
            {"image": True, "audio": True, "clip": True},
            {"image": True, "audio": True, "clip": True},
            {"image": False, "audio": False, "clip": False},
        ]}

        fixed = state_guard.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                      log=self._log)

        self.assertGreater(fixed, 0)
        # المشهد 1: الصوت والكليب اتصححوا، والكليب التالف اتمسح
        self.assertFalse(job["scenes"][1]["audio"])
        self.assertFalse(job["scenes"][1]["clip"])
        self.assertFalse(os.path.exists(os.path.join(self.work, "1.mp4")),
                         "clip without audio must be removed")
        # المشهد 2: بقى معروف إنه جاهز بدل ما يتعاد من الأول
        self.assertTrue(job["scenes"][2]["image"])
        self.assertTrue(job["scenes"][2]["audio"])
        self.assertTrue(job["scenes"][2]["clip"])
        # المشهد 0 ما اتلمسش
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

        fixed = state_guard.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                      log=self._log)

        self.assertEqual(fixed, 0, "a complete job must not change: %s" % (self.logs,))
        self.assertTrue(job["final"])
        self.assertTrue(job["uploaded"])
        self.assertEqual(job["video_id"], "abc")
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp4")))
        self.assertTrue(os.path.exists(os.path.join(self.work, "1.mp4")))

    def test_missing_final_is_flagged_for_rebuild(self):
        self._scene_files(0)
        job = {"scenes": [{"image": True, "audio": True, "clip": True}], "final": True}
        fixed = state_guard.reconcile(job, self.work, os.path.join(self.work, "final.mp4"),
                                      log=self._log)
        self.assertFalse(job["final"])
        self.assertGreaterEqual(fixed, 1)

    def test_uploaded_without_platform_id_is_flagged(self):
        job = {"scenes": [], "uploaded": True}
        fixed = state_guard.reconcile(job, self.work, None, log=self._log)
        self.assertFalse(job["uploaded"])
        self.assertEqual(fixed, 1)

    def test_uploaded_with_platform_id_is_kept(self):
        job = {"scenes": [], "uploaded": True, "fb_video_id": "123"}
        fixed = state_guard.reconcile(job, self.work, None, log=self._log)
        self.assertTrue(job["uploaded"])
        self.assertEqual(fixed, 0)

    def test_empty_job_is_safe(self):
        self.assertEqual(state_guard.reconcile(None, self.work), 0)
        self.assertEqual(state_guard.reconcile({}, self.work), 0)


class WiringTests(unittest.TestCase):
    def test_main_calls_reconcile_before_building(self):
        src = (ROOT / "auto_video_candidate.py").read_text(encoding="utf-8")
        self.assertIn("from state_guard import reconcile", src)
        self.assertIn("reconcile(job, WORK, _final_path)", src)
        # الشرط اللي بيحمي فيديو جاهز من إعادة البناء
        self.assertIn('if not (job.get("final") and os.path.isfile(_final_path)):', src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
