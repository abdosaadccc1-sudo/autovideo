#!/usr/bin/env python3
"""fcntl: الموديول الحقيقي بيفوز على لينكس، والبديل بيشتغل على ويندوز."""
import importlib.util
import os
import subprocess
import sys
import unittest

import helpers  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class RealModuleTests(unittest.TestCase):
    def test_stdlib_fcntl_wins_on_this_platform(self):
        import fcntl
        self.assertTrue(hasattr(fcntl, "flock"))
        # الموديول الحقيقي مش ملف جوه الريبو
        self.assertFalse(getattr(fcntl, "__file__", "").startswith(ROOT),
                         "fcntl اتحمّل من الريبو بدل المكتبة القياسية")

    def test_shim_is_not_importable_as_a_top_level_module(self):
        self.assertIsNone(importlib.util.find_spec("fcntl_shim"))

    def test_no_root_level_module_shadows_stdlib(self):
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        bad = [f for f in os.listdir(ROOT)
               if f.endswith(".py") and f[:-3] in stdlib]
        self.assertEqual(bad, [])


class ShimTests(unittest.TestCase):
    def setUp(self):
        from autovideo.compat import fcntl_shim
        self.shim = fcntl_shim

    def test_constants_exist(self):
        for name in ("LOCK_EX", "LOCK_SH", "LOCK_UN", "LOCK_NB"):
            self.assertTrue(isinstance(getattr(self.shim, name), int))

    def test_flock_accepts_a_file_object_and_an_fd(self):
        import tempfile
        with tempfile.TemporaryFile() as f:
            self.assertIsNone(self.shim.flock(f, self.shim.LOCK_EX))
            self.assertIsNone(self.shim.flock(f.fileno(), self.shim.LOCK_UN))

    def test_lockf_exists(self):
        import tempfile
        with tempfile.TemporaryFile() as f:
            self.assertIsNone(self.shim.lockf(f, self.shim.LOCK_EX))


class FallbackTests(unittest.TestCase):
    def test_import_falls_back_to_the_shim_when_fcntl_is_missing(self):
        code = (
            "import builtins\n"
            "real = builtins.__import__\n"
            "def fake(name, *a, **k):\n"
            "    if name == 'fcntl':\n"
            "        raise ImportError('no fcntl here')\n"
            "    return real(name, *a, **k)\n"
            "builtins.__import__ = fake\n"
            "from autovideo.quran import auto\n"
            "print(auto.fcntl.__name__)\n")
        env = dict(os.environ, PYTHONPATH=ROOT)
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.assertIn("fcntl_shim", out.stdout)

    def test_real_module_is_used_when_available(self):
        code = "from autovideo.quran import auto; print(auto.fcntl.__name__)"
        env = dict(os.environ, PYTHONPATH=ROOT)
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.assertIn("fcntl", out.stdout)
        self.assertNotIn("shim", out.stdout)


if __name__ == "__main__":
    unittest.main()
