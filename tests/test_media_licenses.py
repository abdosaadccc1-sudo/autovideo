#!/usr/bin/env python3
"""media_licenses: سجل مصادر الوسائط."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import media_licenses as L


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = L.ROOT
        L.ROOT = self.tmp.name

    def tearDown(self):
        L.ROOT = self._orig
        self.tmp.cleanup()

    def _asset(self, **kw):
        a = {"asset_type": "audio", "role": "quran_recitation", "provider": "mp3quran",
             "source_id": "mp3q:1:002:003", "license_status": "review_required"}
        a.update(kw)
        return a

    def test_new_id_is_hex(self):
        vid = L.new_video_id()
        self.assertEqual(len(vid), 32)
        self.assertTrue(all(c in "0123456789abcdef" for c in vid))

    def test_record_then_finalize(self):
        vid = L.new_video_id()
        self.assertTrue(L.record_asset(vid, self._asset()))
        pending = os.path.join(L.ROOT, "pending", vid + ".json")
        self.assertTrue(os.path.exists(pending))
        data = L.finalize_video(vid, {"title": "سورة", "surah_number": 2})
        self.assertEqual(data["status"], "complete")
        self.assertEqual(data["metadata"]["title"], "سورة")
        self.assertEqual(len(data["assets"]), 1)
        self.assertFalse(os.path.exists(pending))
        self.assertTrue(os.path.exists(os.path.join(L.ROOT, "records", vid + ".json")))

    def test_same_asset_is_not_duplicated(self):
        vid = L.new_video_id()
        self.assertTrue(L.record_asset(vid, self._asset()))
        self.assertFalse(L.record_asset(vid, self._asset()))
        data = L.finalize_video(vid)
        self.assertEqual(len(data["assets"]), 1)

    def test_different_ayat_are_separate_assets(self):
        vid = L.new_video_id()
        L.record_asset(vid, self._asset(source_id="mp3q:1:002:003"))
        L.record_asset(vid, self._asset(source_id="mp3q:1:002:004"))
        self.assertEqual(len(L.finalize_video(vid)["assets"]), 2)

    def test_bad_status_is_rejected(self):
        with self.assertRaises(ValueError):
            L.record_asset(L.new_video_id(), self._asset(license_status="granted"))

    def test_non_dict_asset_is_rejected(self):
        with self.assertRaises(TypeError):
            L.record_asset(L.new_video_id(), ["nope"])

    def test_bad_video_id_is_rejected(self):
        with self.assertRaises(ValueError):
            L.record_asset("../etc/passwd", self._asset())

    def test_finalize_without_assets_still_makes_a_record(self):
        vid = L.new_video_id()
        data = L.finalize_video(vid, {"title": "x"})
        self.assertEqual(data["assets"], [])
        self.assertEqual(data["status"], "complete")

    def test_assets_survive_finalize_and_more_records_land_in_the_final_file(self):
        vid = L.new_video_id()
        L.record_asset(vid, self._asset(source_id="a1"))
        L.finalize_video(vid)
        L.record_asset(vid, self._asset(source_id="a2"))
        rec = os.path.join(L.ROOT, "records", vid + ".json")
        data = json.load(open(rec, encoding="utf-8"))
        self.assertEqual(len(data["assets"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
