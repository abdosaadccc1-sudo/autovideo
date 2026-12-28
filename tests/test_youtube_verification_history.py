#!/usr/bin/env python3
"""YouTube verification must survive local history and committed-history trimming."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import history, state_commit


class YouTubeVerificationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "history.json")

    def test_all_verification_states_survive_history_save_load_and_trim(self):
        cases = [
            {"status": "verified", "upload_status": "processed", "privacy_status": "public"},
            {"status": "pending", "upload_status": "uploaded", "privacy_status": "private"},
            {"status": "mismatch", "reason": "privacy_mismatch",
             "upload_status": "processed", "privacy_status": "private"},
            {"status": "unknown", "reason": "HTTPError"},
        ]
        for index, verification in enumerate(cases, 1):
            job = {
                "title": "video %d" % index,
                "topic": "topic %d" % index,
                "video_id": "yt-%d" % index,
                "hist_id": index,
                "yt_verification": verification,
                "scenes": [],
            }
            self.assertTrue(history.add(
                job, custom={}, path=self.path,
                build_desc_fn=lambda _job, _platform=None: "description"))
        saved = history.load(self.path)
        self.assertEqual([row["yt_verification"] for row in saved], cases)
        self.assertEqual(
            [row["job"]["yt_verification"] for row in saved], cases)

        committed = state_commit.trim_history(saved)
        self.assertEqual([row["yt_verification"] for row in committed], cases)
        round_trip = json.loads(json.dumps(committed, ensure_ascii=False))
        self.assertEqual([row["yt_verification"] for row in round_trip], cases)

    def test_missing_verification_remains_backward_compatible(self):
        job = {"title": "legacy", "topic": "legacy", "video_id": "yt-old", "scenes": []}
        self.assertTrue(history.add(
            job, custom={}, path=self.path,
            build_desc_fn=lambda _job, _platform=None: "description"))
        rec = history.load(self.path)[0]
        self.assertIsNone(rec["yt_verification"])
        trimmed = state_commit.trim_history([rec])
        self.assertIsNone(trimmed[0]["yt_verification"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
