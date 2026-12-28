#!/usr/bin/env python3
"""Failure-path tests for report-only FFmpeg black/freeze diagnostics.

A failure must be recorded explicitly: never a silent pass, never a crash.
"""
import subprocess
import unittest
from unittest import mock

from autovideo.media import quality


class FailureReportingTests(unittest.TestCase):
    @mock.patch("autovideo.media.quality.shutil.which", return_value=None)
    @mock.patch("autovideo.media.quality.subprocess.run")
    def test_missing_ffmpeg_is_explicit_error(self, run, _which):
        report = quality.analyze_video("final.mp4")
        self.assertFalse(report["ok"])
        self.assertIn("not installed", report["error"])
        self.assertEqual(report["black_segments"], [])
        self.assertEqual(report["freeze_segments"], [])
        run.assert_not_called()

    @mock.patch("autovideo.media.quality.shutil.which",
                return_value="/usr/bin/ffmpeg")
    @mock.patch("autovideo.media.quality.subprocess.run",
                side_effect=OSError("Exec format error"))
    def test_oserror_is_explicit_error(self, _run, _which):
        report = quality.analyze_video("final.mp4")
        self.assertFalse(report["ok"])
        self.assertIn("Exec format error", report["error"])
        self.assertEqual(report["black_segments"], [])
        self.assertEqual(report["freeze_segments"], [])

    @mock.patch("autovideo.media.quality.shutil.which",
                return_value="/usr/bin/ffmpeg")
    @mock.patch("autovideo.media.quality.subprocess.run")
    def test_nonzero_exit_is_explicit_error(self, run, _which):
        run.return_value = subprocess.CompletedProcess(
            ["ffmpeg"], 1,
            stderr="Invalid data found when processing input", stdout="")
        report = quality.analyze_video("final.mp4")
        self.assertFalse(report["ok"])
        self.assertIn("Invalid data", report["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
