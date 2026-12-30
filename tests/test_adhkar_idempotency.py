"""Regression tests for fresh adhkar artifacts and real platform IDs."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo import history
from autovideo.adhkar import auto, library


DATA = [{"category": "أذكار الصباح", "audio": "/a.mp3",
         "array": [{"id": 1, "text": "ذكر الصباح"}]}]


class AdhkarIdempotencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.raw = os.path.join(root, "adhkar_raw.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self.out = os.path.join(root, "out")
        os.makedirs(self.out)
        self.state = os.path.join(root, "state.json")
        self.hist = os.path.join(root, "history.json")
        self.old = (library.RAW_FILE, auto.STATE_FILE, auto.OUT_DIR,
                    auto.LOG_FILE, auto.LOCK_FILE, history.HIST_FILE)
        library.RAW_FILE = self.raw
        auto.STATE_FILE = self.state
        auto.OUT_DIR = self.out
        auto.LOG_FILE = os.path.join(root, "adhkar.log")
        auto.LOCK_FILE = os.path.join(root, ".lock")
        history.HIST_FILE = self.hist

    def tearDown(self):
        (library.RAW_FILE, auto.STATE_FILE, auto.OUT_DIR,
         auto.LOG_FILE, auto.LOCK_FILE, history.HIST_FILE) = self.old
        self.tmp.cleanup()

    def test_latest_video_rejects_unchanged_previous_artifact(self):
        stale = os.path.join(self.out, "yesterday.mp4")
        Path(stale).write_bytes(b"old video")
        before = auto._video_snapshot(self.out)
        self.assertIsNone(auto._latest_video(self.out, previous=before))

    def test_latest_video_accepts_new_artifact(self):
        before = auto._video_snapshot(self.out)
        fresh = os.path.join(self.out, "today.mp4")
        Path(fresh).write_bytes(b"new video")
        self.assertEqual(auto._latest_video(self.out, previous=before), fresh)

    def test_history_persists_real_youtube_and_facebook_ids(self):
        def runner(cmd, **kwargs):
            Path(os.path.join(self.out, "fresh.mp4")).write_bytes(b"x" * 2048)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch.dict(os.environ, {"AV_NO_SLOT_GUARD": "1"}), \
             mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               return_value="YT_REAL_ID_123"), \
             mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               return_value="FB_REAL_ID_456"), \
             mock.patch.object(auto.adhkar_publish, "upload_facebook_story",
                               return_value=True):
            auto.run(0, fb=True, dhikr=1,
                     cfg={"upload_youtube": True, "upload_facebook": True},
                     runner=runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)

        rows = json.loads(Path(self.hist).read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["yt"], "YT_REAL_ID_123")
        self.assertEqual(rows[0]["fb"], "FB_REAL_ID_456")
        self.assertTrue(rows[0]["want"]["yt"])
        self.assertTrue(rows[0]["want"]["fb"])

    def test_stale_video_is_not_published_when_build_creates_nothing(self):
        stale = os.path.join(self.out, "old.mp4")
        Path(stale).write_bytes(b"old video")
        publish = mock.Mock(return_value="SHOULD_NOT_PUBLISH")

        def runner(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch.dict(os.environ, {"AV_NO_SLOT_GUARD": "1"}), \
             mock.patch.object(auto.adhkar_publish, "publish_youtube", publish):
            auto.run(0, fb=False, dhikr=1, cfg={"upload_youtube": True},
                     runner=runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)

        publish.assert_not_called()
        self.assertFalse(os.path.exists(self.hist))


if __name__ == "__main__":
    unittest.main()
