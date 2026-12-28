#!/usr/bin/env python3
"""Tests for report-only FFmpeg black/freeze diagnostics."""
import subprocess
import unittest
from unittest import mock

from autovideo.media import quality


class ParseDiagnosticsTests(unittest.TestCase):
    def test_parses_and_sorts_black_and_freeze_intervals(self):
        log = (
            "[blackdetect] black_start:3.000 black_end:4.500 black_duration:1.500\n"
            "[freezedetect] freeze_start:8.250 freeze_end:11.000 freeze_duration:2.750\n"
        )
        items = quality.parse_diagnostics(log)
        self.assertEqual([x["kind"] for x in items], ["black", "freeze"])
        self.assertEqual(items[0]["duration"], 1.5)
        self.assertEqual(items[1]["start"], 8.25)

    def test_ignores_malformed_and_negative_intervals(self):
        log = (
            "black_start:bad black_end:2.0\n"
            "black_start:-2.0 black_end:1.0\n"
            "freeze_start:4.0 freeze_end:3.0\n"
        )
        self.assertEqual(quality.parse_diagnostics(log), [])

    @mock.patch("autovideo.media.quality.shutil.which", return_value="/usr/bin/ffmpeg")
    @mock.patch("autovideo.media.quality.subprocess.run")
    def test_success_is_report_only_and_returns_segments(self, run, _which):
        run.return_value = subprocess.CompletedProcess(
            ["ffmpeg"], 0,
            stderr="black_start:1.0 black_end:2.5 black_duration:1.5",
            stdout="")
        report = quality.analyze_video("final.mp4")
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["black_segments"]), 1)
        self.assertEqual(report["freeze_segments"], [])

    @mock.patch("autovideo.media.quality.shutil.which", return_value="/usr/bin/ffmpeg")
    @mock.patch("autovideo.media.quality.subprocess.run",
                side_effect=subprocess.TimeoutExpired("ffmpeg", 600))
    def test_timeout_is_nonfatal_diagnostic(self, _run, _which):
        report = quality.analyze_video("final.mp4")
        self.assertFalse(report["ok"])
        self.assertIn("timed out", report["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
