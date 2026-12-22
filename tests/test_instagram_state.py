#!/usr/bin/env python3
"""إنستجرام: مفيش كتابة على state.json من غير ما حد يطلبها،
ومفيش نسخة مؤقتة بتفضل على الجهاز بعد الرفع.
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers
from helpers import FakeResponse

from autovideo import publish
from autovideo.publish import instagram as ig

MAIN_JOB = {
    "title": "main video",
    "scenes": [{"image": True, "audio": True, "clip": True}],
    "required_uploads": {"yt": True},
}


class FakeHTTP:
    def __init__(self, final_status="FINISHED"):
        self.calls = []
        self.final_status = final_status

    def post(self, url, *a, **k):
        self.calls.append(("post", url))
        if "media_publish" in url:
            return FakeResponse(200, {"id": "media-1"})
        if url.endswith("/media"):
            return FakeResponse(200, {"id": "c1", "uri": "https://upload.invalid/u"})
        return FakeResponse(200, {})

    def get(self, url, *a, **k):
        self.calls.append(("get", url))
        if "upload.invalid" in url:
            return FakeResponse(200, {"offset": 999999})
        return FakeResponse(200, {"status_code": self.final_status})


class NoStateNoWriteTests(unittest.TestCase):
    """quran_video.py بينادي upload_instagram من غير state."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state_file = os.path.join(self.tmp.name, "state.json")
        with open(self.state_file, "w", encoding="utf-8") as f:
            json.dump({"used_topics": ["topic-a"], "job": MAIN_JOB}, f)
        self.before = Path(self.state_file).read_bytes()
        self._orig_deliver = ig.deliver
        self._orig_save = ig._save_state
        self.seen = []

        def fake_deliver(job, video_path, st, cfg, save_callback=None, **kw):
            # نفس اللي _persist بيعمله
            self.seen.append((st, save_callback))
            st["job"] = job
            if save_callback:
                save_callback(st)
            return "media-1"

        ig.deliver = fake_deliver
        # ده اللي بيحصل لو المرفوع كتب على state.json
        ig._save_state = lambda st: Path(self.state_file).write_text(
            json.dumps(st), encoding="utf-8")

    def tearDown(self):
        ig.deliver = self._orig_deliver
        ig._save_state = self._orig_save
        self.tmp.cleanup()

    def test_upload_without_state_leaves_state_file_identical(self):
        result = ig.upload_instagram({"title": "quran video"}, "q.mp4", st=None,
                                     cfg={"ig_user_id": "1", "fb_page_token": "T"})
        self.assertEqual(result, "media-1")
        self.assertEqual(Path(self.state_file).read_bytes(), self.before,
                         "state.json must not change when no state was passed")

    def test_next_main_run_still_finds_its_scenes(self):
        ig.upload_instagram({"title": "quran video"}, "q.mp4", st=None,
                            cfg={"ig_user_id": "1", "fb_page_token": "T"})
        with open(self.state_file, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["job"]["title"], "main video")
        self.assertTrue(data["job"]["scenes"], "the main job must keep its scenes")
        self.assertEqual(data["used_topics"], ["topic-a"])

    def test_panel_style_call_still_saves(self):
        saved = []
        state = {"job": {"title": "main video"}}
        ig.upload_instagram({"title": "t"}, "q.mp4", st=state, save_callback=saved.append,
                            cfg={"ig_user_id": "1", "fb_page_token": "T"})
        self.assertEqual(len(saved), 1, "a caller that passes a callback must still be called")
        self.assertEqual(saved[0]["job"], {"title": "t"})


class FixTempCleanupTests(unittest.TestCase):
    """_fix بيكتب final.mp4.ig.mp4، ولازم يتمسح بعد الرفع."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name)
        self._orig_fix = ig._fix
        self._orig_dur = ig._duration
        ig._duration = lambda p: 30.0
        self.cfg = {"ig_user_id": "1789", "fb_page_token": "TOK"}

    def tearDown(self):
        ig._fix = self._orig_fix
        ig._duration = self._orig_dur
        self.tmp.cleanup()

    def _fix_creates_copy(self):
        out = self.video + ".ig.mp4"
        shutil.copyfile(self.video, out)
        return out

    def test_temp_copy_removed_after_success(self):
        ig._fix = lambda p: self._fix_creates_copy()
        result = ig.deliver({}, self.video, {}, self.cfg, http=FakeHTTP())
        self.assertEqual(result, "media-1")
        self.assertFalse(os.path.exists(self.video + ".ig.mp4"),
                         "the re-encoded copy must be removed after a successful upload")
        self.assertTrue(os.path.exists(self.video), "the original must stay")

    def test_temp_copy_removed_after_failure(self):
        ig._fix = lambda p: self._fix_creates_copy()
        with self.assertRaises(ig.InstagramUploadError):
            ig.deliver({}, self.video, {}, self.cfg, http=FakeHTTP(final_status="ERROR"))
        self.assertFalse(os.path.exists(self.video + ".ig.mp4"),
                         "the re-encoded copy must be removed after a failed upload")

    def test_original_kept_when_no_reencode_happens(self):
        ig._fix = lambda p: p
        result = ig.deliver({}, self.video, {}, self.cfg, http=FakeHTTP())
        self.assertEqual(result, "media-1")
        self.assertTrue(os.path.exists(self.video), "the original must never be deleted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
