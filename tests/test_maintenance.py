#!/usr/bin/env python3
"""pipeline/maintenance.py و pipeline/local.py: التنظيف الآمن والحفظ المحلي."""
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.pipeline import local, maintenance


class WipeWorkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def touch(self, name, size=10):
        p = os.path.join(self.work, name)
        Path(p).write_bytes(b"x" * size)
        return p

    def test_removes_only_known_temp_files(self):
        keep = ["final.mp4", "0.mp4.ig.mp4", "0.mp4.trim.mp4", "notes.md", "thumb.png"]
        drop = ["0.jpg", "1.mp3", "2.mp4", "0_src.mp4", "3_b.jpg", "intro_n.mp4",
                "list.txt", "final_m.mp4"]
        for n in keep + drop:
            self.touch(n)
        os.makedirs(os.path.join(self.work, "quran"))
        Path(os.path.join(self.work, "quran", "0.mp4")).write_bytes(b"x")

        removed = maintenance.wipe_work(self.work)
        self.assertEqual(removed, len(drop))
        for n in keep:
            self.assertTrue(os.path.exists(os.path.join(self.work, n)), n)
        self.assertTrue(os.path.isdir(os.path.join(self.work, "quran")))

    def test_unknown_names_are_kept(self):
        self.touch("something_else.txt")
        self.assertEqual(maintenance.wipe_work(self.work), 0)
        self.assertTrue(os.path.exists(os.path.join(self.work, "something_else.txt")))


class HealthCheckTests(unittest.TestCase):
    def test_missing_keys_raise(self):
        with self.assertRaises(Exception):
            maintenance.health_check(cfg={}, base=tempfile.gettempdir(),
                                     need_network=False)

    def test_low_disk_raises(self):
        cfg = {"gemini_key": "k", "yt_client_id": "a", "yt_client_secret": "b",
               "yt_refresh_token": "c", "min_free_gb": 10 ** 9}
        with self.assertRaises(Exception) as ctx:
            maintenance.health_check(cfg=cfg, base=tempfile.gettempdir(),
                                     need_network=False)
        self.assertIn("disk space", str(ctx.exception))


class SaveLocalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "final.mp4")
        Path(self.src).write_bytes(b"v" * 5000)
        self.dst = os.path.join(self.tmp.name, "downloads")

    def tearDown(self):
        self.tmp.cleanup()

    def test_copies_to_a_unique_name(self):
        out = local.save_local(self.src, "video", dst_dir=self.dst)
        self.assertTrue(os.path.exists(out))
        self.assertEqual(Path(out).read_bytes(), Path(self.src).read_bytes())
        self.assertFalse(os.path.exists(out + ".tmp"))

    def test_second_save_does_not_overwrite_the_first(self):
        a = local.save_local(self.src, "video", dst_dir=self.dst)
        b = local.save_local(self.src, "video", dst_dir=self.dst)
        self.assertNotEqual(a, b)
        self.assertTrue(os.path.exists(a))
        self.assertTrue(os.path.exists(b))

    def test_missing_source_returns_none(self):
        self.assertIsNone(local.save_local("/nonexistent.mp4", "video", dst_dir=self.dst))


if __name__ == "__main__":
    unittest.main(verbosity=2)
