#!/usr/bin/env python3
"""quran/mp3quran.py: الكتالوج، التوقيتات، والقص."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import mp3quran as M

CATALOG = {"reciters": [
    {"id": 1, "name": "قارئ مسموح", "recordings": [
        {"id": 101, "name": "مرتل", "server": "https://server1.example/", "surah_list": ["1", "2"]}]},
    {"id": 2, "name": "محمود خليل الحصري", "recordings": [
        {"id": 202, "name": "مرتل", "server": "https://server2.example/", "surah_list": ["1"]}]},
    {"id": 3, "name": "قارئ تالت", "recordings": [
        {"id": 303, "name": "مرتل", "server": "http://plain.example/", "surah_list": ["1"]}]},
]}

READS = [{"id": 7, "folder_url": "https://server1.example/", "soar_count": 114}]
TIMING = {"data": [{"ayah": 1, "start_time": 0, "end_time": 4000},
                   {"ayah": 2, "start_time": 4000, "end_time": 9000},
                   {"ayah": 3, "start_time": 9000, "end_time": 15000}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = os.path.join(self.tmp.name, "quran_reciters.json")
        Path(self.cat).write_text(json.dumps(CATALOG, ensure_ascii=False), encoding="utf-8")
        self.cache = os.path.join(self.tmp.name, "reads.json")
        Path(self.cache).write_text(json.dumps(READS), encoding="utf-8")
        self.work = os.path.join(self.tmp.name, "work")

    def tearDown(self):
        self.tmp.cleanup()

    def _req(self, url):
        if url.endswith("/reads"):
            return json.dumps(READS).encode()
        return json.dumps(TIMING).encode()


class CatalogTests(Base):
    def test_famous_and_http_entries_are_dropped(self):
        recs = M.all_recordings(self.cat)
        self.assertEqual([r["id"] for r in recs], [101])
        self.assertEqual(recs[0]["server"], "https://server1.example/")

    def test_recordings_keep_only_timed(self):
        recs = M.recordings(self.cache, self.cat, self._req)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["read_id"], 7)
        self.assertEqual(recs[0]["timed"], 114)

    def test_resolve_rejects_old_selector(self):
        with self.assertRaises(ValueError):
            M.resolve("Husary_128kbps", self.cache, self.cat, self._req)

    def test_resolve_unknown_id(self):
        with self.assertRaises(ValueError):
            M.resolve("mp3q:999", self.cache, self.cat, self._req)

    def test_resolve_ok(self):
        self.assertEqual(M.resolve("mp3q:101", self.cache, self.cat, self._req)["id"], 101)

    def test_folder_normalisation(self):
        self.assertEqual(M._folder("https://WWW.Server1.example/"), "server1.example")

    def test_parse_reads_tolerates_junk(self):
        raw = [{"nope": 1}, {"id": 5, "folder_url": "https://a/", "soar_count": 3}]
        self.assertEqual(M._parse_reads(raw), {"a": (5, 3)})

    def test_parse_reads_unwraps_dict(self):
        raw = {"meta": {"x": 1}, "data": [{"id": 6, "folder_url": "https://b/", "soar_count": 114}]}
        self.assertEqual(M._parse_reads(raw), {"b": (6, 114)})


class TimingTests(Base):
    def test_timing_is_seconds(self):
        t = M.get_timing(101, 1, self.work, self._req, self.cache, self.cat)
        self.assertEqual(t[1], (0.0, 4.0))
        self.assertEqual(t[3], (9.0, 15.0))

    def test_timing_is_cached(self):
        M.get_timing(101, 1, self.work, self._req, self.cache, self.cat)
        calls = []

        def req(url):
            calls.append(url)
            return json.dumps(TIMING).encode()
        M.get_timing(101, 1, self.work, req, self.cache, self.cat)
        self.assertEqual(calls, [])

    def test_empty_timing_raises(self):
        def req(url):
            return json.dumps({"data": []}).encode()
        with self.assertRaises(ValueError):
            M.get_timing(101, 1, self.work, req, self.cache, self.cat)

    def test_validate_range_ok(self):
        item, timing = M.validate_range("mp3q:101", 1, 1, 3, self.cache, self.cat, self._req,
                                        self.work)
        self.assertEqual(item["id"], 101)
        self.assertIn(2, timing)

    def test_validate_range_rejects_too_many_ayat(self):
        with self.assertRaises(ValueError):
            M.validate_range("mp3q:101", 1, 1, 20, self.cache, self.cat, self._req, self.work)

    def test_validate_range_rejects_surah_not_in_recording(self):
        with self.assertRaises(ValueError):
            M.validate_range("mp3q:101", 50, 1, 3, self.cache, self.cat, self._req, self.work)


class ClipTests(Base):
    def test_surah_audio_is_downloaded_once(self):
        calls = []

        def req(url):
            calls.append(url)
            return b"x" * 2000
        p = M.surah_audio({"id": 101, "server": "https://s/"}, 2, self.work, req)
        M.surah_audio({"id": 101, "server": "https://s/"}, 2, self.work, req)
        self.assertEqual(len(calls), 1)
        self.assertTrue(os.path.exists(p))

    def test_small_download_is_rejected(self):
        with self.assertRaises(ValueError):
            M.surah_audio({"id": 1, "server": "https://s/"}, 1, self.work, lambda u: b"x")

    def test_clip_ayah_runs_ffmpeg(self):
        Path(os.path.join(self.work, "mp3quran_read101_002.mp3")).parent.mkdir(
            parents=True, exist_ok=True)
        Path(os.path.join(self.work, "mp3quran_read101_002.mp3")).write_bytes(b"x" * 2000)
        cmds = []

        def runner(cmd, **kw):
            cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"y" * 900)
        p = M.clip_ayah({"id": 101}, 2, 1, {1: (0.0, 4.0)}, self.work, runner)
        self.assertTrue(os.path.exists(p))
        self.assertIn("-ss", cmds[0])
        self.assertIn("0.000", cmds[0])

    def test_quick_clip_rejects_tiny_output(self):
        p = os.path.join(self.work, "q.mp3")
        os.makedirs(self.work, exist_ok=True)

        def runner(cmd, **kw):
            Path(cmd[-1]).write_bytes(b"z")
        self.assertFalse(M.quick_clip("https://s/1.mp3", 0, 5, p, runner))


if __name__ == "__main__":
    unittest.main(verbosity=2)
