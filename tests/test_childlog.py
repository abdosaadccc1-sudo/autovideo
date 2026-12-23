#!/usr/bin/env python3
"""فشل عملية ابن لازم يبان سببه في اللوج، مش "كود 1" وبس."""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import childlog
from autovideo.adhkar import auto as adhkar_auto


class DescribeTests(unittest.TestCase):
    def _err(self, stderr="", stdout="", code=1):
        return subprocess.CalledProcessError(
            code, ["python", "-m", "autovideo.adhkar.reel_video", "--cat", "1"],
            output=stdout, stderr=stderr)

    def test_the_message_has_the_command_exit_code_and_stderr(self):
        msg = childlog.describe(self._err(stderr="RuntimeError: مفيش خلفيات في adhkar_bgs"),
                                "reel_video")
        self.assertIn("reel_video failed: exit 1", msg)
        self.assertIn("autovideo.adhkar.reel_video", msg)
        self.assertIn("مفيش خلفيات في adhkar_bgs", msg)

    def test_stdout_and_stderr_are_both_shown(self):
        msg = childlog.describe(self._err(stderr="err line", stdout="out line"))
        self.assertIn("out line", msg)
        self.assertIn("err line", msg)

    def test_long_output_is_truncated_to_the_tail(self):
        msg = childlog.describe(self._err(stderr="x" * 10000), limit=100)
        self.assertLess(len(msg), 1200)
        self.assertIn("xxx", msg)

    def test_bytes_output_is_decoded(self):
        e = subprocess.CalledProcessError(1, ["ffmpeg"], output=b"bad bytes")
        self.assertIn("bad bytes", childlog.describe(e))

    def test_missing_output_is_fine(self):
        msg = childlog.describe(subprocess.CalledProcessError(2, ["x"]))
        self.assertIn("exit 2", msg)


class RunCheckedTests(unittest.TestCase):
    def test_output_is_logged_and_the_error_still_raises(self):
        logs = []

        def runner(cmd, **kw):
            raise subprocess.CalledProcessError(1, cmd, output="", stderr="boom")

        with self.assertRaises(subprocess.CalledProcessError):
            childlog.run_checked(["x"], label="child", log=logs.append, runner=runner)
        self.assertTrue(any("boom" in m for m in logs), logs)

    def test_success_returns_the_result_without_logging(self):
        logs = []
        r = childlog.run_checked(["x"], log=logs.append,
                                 runner=lambda cmd, **kw: mock.Mock(returncode=0))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(logs, [])


class AdhkarChildTests(unittest.TestCase):
    def test_a_failed_reel_child_prints_its_stderr(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "adhkar")
        seen = []

        def failing_runner(cmd, **kw):
            raise subprocess.CalledProcessError(
                1, cmd, output="VIDEO: none",
                stderr="RuntimeError: مفيش خلفيات في adhkar_bgs")

        with mock.patch.object(adhkar_auto, "_latest_video", lambda d: None), \
             mock.patch.object(adhkar_auto, "get_next_dhikr_ids",
                               lambda *a, **k: ([13], "13")), \
             mock.patch.object(adhkar_auto, "log", seen.append), \
             mock.patch.object(adhkar_auto, "LOG_FILE",
                               os.path.join(tmp.name, "adhkar.log")), \
             mock.patch.object(adhkar_auto, "STATE_FILE",
                               os.path.join(tmp.name, "state.json")):
            with self.assertRaises(subprocess.CalledProcessError):
                adhkar_auto.run(1, False, True, cfg={"adhkar_dir": target},
                                runner=failing_runner)
        text = "\n".join(str(x) for x in seen)
        self.assertIn("مفيش خلفيات في adhkar_bgs", text)
        self.assertIn("reel_video cat 1 dhikr 13", text)


if __name__ == "__main__":
    unittest.main()
