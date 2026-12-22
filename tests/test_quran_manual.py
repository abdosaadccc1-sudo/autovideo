#!/usr/bin/env python3
"""quran/manual.py: أداة الضبط اليدوي (السيرفر المحلي)."""
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import manual


class UnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self._orig = (manual.WORK, manual.AUDIO_DIR, manual.BG_DIR, manual.OUT_DIR,
                      manual.SETTINGS, manual.CONFIG)
        manual.WORK = d / "work"
        manual.AUDIO_DIR = manual.WORK / "audio"
        manual.BG_DIR = manual.WORK / "backgrounds"
        manual.OUT_DIR = manual.WORK / "edited"
        manual.SETTINGS = d / "quran_manual_settings.json"
        manual.CONFIG = d / "config.json"

    def tearDown(self):
        (manual.WORK, manual.AUDIO_DIR, manual.BG_DIR, manual.OUT_DIR,
         manual.SETTINGS, manual.CONFIG) = self._orig
        self.tmp.cleanup()

    def test_settings_round_trip(self):
        manual.writej(manual.SETTINGS, {"start": 5, "end": 60})
        self.assertEqual(manual.readj(manual.SETTINGS, {}), {"start": 5, "end": 60})

    def test_missing_settings_gives_default(self):
        self.assertEqual(manual.readj(manual.SETTINGS, {"start": 0}), {"start": 0})

    def test_file_name_is_sanitised(self):
        self.assertEqual(manual.fname(112, "Al Ikhlas"), "112_Al_Ikhlas.mp3")
        self.assertEqual(manual.fname(1, "Al Fatihah"), "1_Al_Fatihah.mp3")

    def test_unknown_source_is_rejected(self):
        with self.assertRaises(ValueError):
            manual.get_audio(1, "unknown")

    def test_sadaqah_only_has_its_own_surahs(self):
        with self.assertRaises(ValueError):
            manual.get_audio(2, "sadaqah")

    def test_luhaidan_range_is_checked(self):
        with self.assertRaises(ValueError):
            manual.get_audio(115, "luhaidan")

    def test_small_existing_file_is_not_replaced(self):
        manual.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        p = manual.AUDIO_DIR / "luhaidan_001.mp3"
        p.write_bytes(b"x")
        with self.assertRaises(ValueError):
            manual.get_audio(1, "luhaidan")
        self.assertEqual(p.read_bytes(), b"x")

    def test_backgrounds_need_a_pixabay_key(self):
        manual.CONFIG.write_text(json.dumps({}), encoding="utf-8")
        with self.assertRaises(ValueError):
            manual.get_backgrounds()


class ServerTests(UnitTests):
    def test_settings_endpoint(self):
        manual.SETTINGS.write_text(json.dumps({"start": 7, "end": 90}), encoding="utf-8")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), manual.Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            url = "http://127.0.0.1:%d/api/settings" % srv.server_address[1]
            with urllib.request.urlopen(url, timeout=5) as r:
                data = json.loads(r.read())
            self.assertEqual(data, {"start": 7.0, "end": 90.0})
        finally:
            srv.shutdown()
            srv.server_close()

    def test_page_is_served(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), manual.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/" % srv.server_address[1]
            with urllib.request.urlopen(url, timeout=5) as r:
                body = r.read().decode("utf-8")
            self.assertIn("ضبط التلاوة", body)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
