#!/usr/bin/env python3
"""panel/runners.py: مشغّل جدولة الأذكار."""
import os
import subprocess
import tempfile
import time
import unittest

import helpers  # noqa: F401

from autovideo.panel import runners


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "sched.log")
        runners.STOP.clear()

    def tearDown(self):
        runners.stop()
        for _ in range(100):
            if runners.status()["thread"] is None if "thread" in runners.status() else True:
                break
            time.sleep(0.02)
        with runners.LOCK:
            th = runners.STATE["thread"]
        if th is not None:
            th.join(timeout=1)
        runners.STOP.clear()
        self.tmp.cleanup()

    def test_start_then_stop(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)

        ok, msg = runners.start(runner=fake, interval=0.01, log_path=self.log)
        self.assertTrue(ok)
        self.assertIn("تم تشغيل", msg)
        for _ in range(100):
            if calls:
                break
            __import__("time").sleep(0.02)
        self.assertTrue(calls)
        self.assertIn("autovideo.adhkar.auto", calls[0])
        st = runners.stop()
        self.assertFalse(st["enabled"])
        with open(self.log, encoding="utf-8") as f:
            self.assertIn("SCHEDULER CHECK", f.read())

    def test_second_start_while_running(self):
        ok1, _ = runners.start(runner=lambda c, **k: subprocess.CompletedProcess(c, 0),
                               interval=0.05, log_path=self.log)
        ok2, msg = runners.start(runner=lambda c, **k: subprocess.CompletedProcess(c, 0),
                                 interval=0.05, log_path=self.log)
        self.assertTrue(ok1 and ok2)
        self.assertIn("تعمل بالفعل", msg)
        runners.stop()
        time.sleep(0.1)

    def test_error_is_recorded(self):
        def boom(cmd, **kw):
            raise RuntimeError("boom")
        runners.start(runner=boom, interval=0.01, log_path=self.log)
        for _ in range(100):
            if runners.status()["last_error"]:
                break
            time.sleep(0.02)
        self.assertIn("boom", runners.status()["last_error"] or "")
        runners.stop()

    def test_status_shape(self):
        st = runners.status()
        for k in ("enabled", "alive", "last_check", "last_exit", "last_error"):
            self.assertIn(k, st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
