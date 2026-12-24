#!/usr/bin/env python3
"""حد إنستجرام بقى قناة: الفيديو الطويل بينشر مقطعه بدل ما يتخطى.

لو مفيش مقاطع جاهزة، السلوك القديم (تخطي بسطر في اللوج) زي ما هو - الاختبار
ده بيثبت الحالتين، وإن المقطع اللي بيطلع هو اللي طوله في الحد.
"""
import contextlib
import io
import os
import tempfile
import unittest

import helpers
from helpers import FakeResponse

from autovideo.publish import instagram


class RecordingHTTP:
    def __init__(self, file_size=5000):
        self.calls = []
        self.file_size = file_size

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
            return FakeResponse(200, {"offset": self.file_size})
        return FakeResponse(200, {"status_code": "FINISHED"})


class ClipInsteadOfSkipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = helpers.temp_video(self.tmp.name)
        self.clips_dir = os.path.join(self.tmp.name, "clips")
        os.makedirs(self.clips_dir, exist_ok=True)
        self.clip = os.path.join(self.clips_dir, "clip_01.mp4")
        with open(self.clip, "wb") as f:
            f.write(b"x" * 40000)
        self._orig_dur = instagram._duration
        self._orig_fix = instagram._fix
        instagram._fix = lambda p: p
        self.cfg = {"ig_user_id": "1789", "fb_page_token": "TOK"}
        self.http = RecordingHTTP()

    def tearDown(self):
        instagram._duration = self._orig_dur
        instagram._fix = self._orig_fix
        self.tmp.cleanup()

    def _job(self, **kw):
        job = {"clips": [{"path": self.clip, "seconds": 28.5}]}
        job.update(kw)
        return job

    def _cfg(self, **kw):
        cfg = dict(self.cfg, ig_clips_enabled=True)
        cfg.update(kw)
        return cfg

    def test_a_long_video_publishes_its_clip_instead_of_skipping(self):
        instagram._duration = lambda p: 74.25 if p == self.video else 28.5
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = instagram.deliver(self._job(), self.video, {}, self._cfg(),
                                       http=self.http)
        self.assertEqual(result, "media-1")
        self.assertTrue(self.http.calls, "لازم يكون فيه رفع فعلي")
        self.assertIn("clip_01.mp4", out.getvalue())

    def test_the_clip_is_not_published_while_ig_clips_enabled_is_off(self):
        # الافتراضي: المقاطع بتتعمل وتتسجل، بس مابتتنشرش لحد ما حد يشوف واحد
        instagram._duration = lambda p: 74.25 if p == self.video else 28.5
        out = io.StringIO()
        with self.assertRaises(instagram.InstagramSkipped):
            with contextlib.redirect_stdout(out):
                instagram.deliver(self._job(), self.video, {}, self.cfg, http=self.http)
        self.assertEqual(self.http.calls, [])
        self.assertIn("ig_clips_enabled is off", out.getvalue())

    def test_without_clips_the_old_skip_still_happens(self):
        instagram._duration = lambda p: 74.25
        with self.assertRaises(instagram.InstagramSkipped):
            instagram.deliver({}, self.video, {}, self.cfg, http=self.http)
        self.assertEqual(self.http.calls, [], "مفيش طلب قبل التخطي")

    def test_a_clip_longer_than_the_limit_is_not_used(self):
        instagram._duration = lambda p: 74.25
        job = {"clips": [{"path": self.clip, "seconds": 80}]}
        with self.assertRaises(instagram.InstagramSkipped):
            instagram.deliver(job, self.video, {}, self._cfg(), http=self.http)

    def test_raising_the_limit_publishes_the_full_video_again(self):
        instagram._duration = lambda p: 74.25
        cfg = dict(self.cfg, ig_max_seconds=120)
        result = instagram.deliver(self._job(), self.video, {}, cfg,
                                           http=self.http)
        self.assertEqual(result, "media-1")

    def test_a_missing_clip_file_falls_back_to_the_skip(self):
        instagram._duration = lambda p: 74.25
        os.remove(self.clip)
        with self.assertRaises(instagram.InstagramSkipped):
            instagram.deliver(self._job(), self.video, {}, self.cfg,
                                      http=self.http)


if __name__ == "__main__":
    unittest.main()
