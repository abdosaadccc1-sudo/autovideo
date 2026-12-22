#!/usr/bin/env python3
"""quran/manual_cut.py: القص اليدوي."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import manual_cut


class CutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.audio = d / "audio"
        self.out = d / "edited"
        self.audio.mkdir()
        (self.audio / "112_Al_Ikhlas.mp3").write_bytes(b"a" * 20000)
        self.settings = d / "quran_manual_settings.json"
        self.settings.write_text(json.dumps({"start": 10, "end": 50}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _runner(self, cmd, **kw):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="100.0\n", stderr="")
        Path(cmd[-1]).write_bytes(b"m4a")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def _run(self, answers):
        it = iter(answers)
        return manual_cut.main(input_fn=lambda prompt="": next(it), runner=self._runner,
                               audio_dir=self.audio, out_dir=self.out,
                               settings=self.settings, log=lambda m: None)

    def test_cuts_between_percentages(self):
        dest = self._run(["1", "نعم"])
        self.assertTrue(os.path.exists(dest))
        self.assertTrue(dest.endswith("112_Al_Ikhlas_cut_10-50.m4a"))

    def test_refusing_confirm_writes_nothing(self):
        with self.assertRaises(SystemExit):
            self._run(["1", "لا"])
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))

    def test_existing_output_is_not_overwritten(self):
        self._run(["1", "نعم"])
        with self.assertRaises(SystemExit):
            self._run(["1", "نعم"])

    def test_bad_choice(self):
        with self.assertRaises(SystemExit):
            self._run(["9"])

    def test_bad_settings(self):
        self.settings.write_text(json.dumps({"start": 60, "end": 40}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            self._run(["1", "نعم"])

    def test_no_recordings(self):
        for f in self.audio.iterdir():
            f.unlink()
        with self.assertRaises(SystemExit):
            self._run(["1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
