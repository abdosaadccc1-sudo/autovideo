"""اختبار بوابة «الفيديو من التشغيل ده» قبل النشر.

work/final.mp4 متسجل في الريبو، فأي تشغيل بيفشل قبل الرندر كان بيلاقي فيديو
تشغيل قديم في work/ ويبعته على TikTok. العلامة (work/.run-id) بتتكتب بعد
الرندر بس، وبتحمل رقم التشغيل، والباب بيتقفل لو الرقم مختلف أو العلامة غايبة.
"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from autovideo.publish import fresh, tiktok_ci


def _video(tmp, name="final.mp4", size=32):
    path = os.path.join(tmp, name)
    with open(path, "wb") as f:
        f.write(b"\0" * size)
    return path


class FreshMarkerTest(unittest.TestCase):
    def test_a_marked_video_is_fresh_in_the_same_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                self.assertEqual(fresh.mark(video), 0)
                self.assertTrue(fresh.is_fresh(video))
                self.assertEqual(fresh.reason(video), "")

    def test_a_video_from_an_earlier_run_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                fresh.mark(video)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4343"}):
                self.assertFalse(fresh.is_fresh(video))
                self.assertIn("4242", fresh.reason(video))

    def test_a_video_without_a_marker_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                self.assertFalse(fresh.is_fresh(video))

    def test_an_unreadable_marker_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with open(fresh.marker_path(video), "w", encoding="utf-8") as f:
                f.write("{not json")
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                self.assertFalse(fresh.is_fresh(video))

    def test_a_missing_video_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                self.assertFalse(fresh.is_fresh(os.path.join(tmp, "nope.mp4")))
                self.assertEqual(fresh.mark(os.path.join(tmp, "nope.mp4")), 1)

    def test_the_check_command_says_skipped_and_returns_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = fresh.main(["fresh", "check", video])
                self.assertEqual(rc, 1)
                self.assertIn("SKIPPED", buf.getvalue())

    def test_the_check_command_passes_a_fresh_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                fresh.mark(video)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = fresh.main(["fresh", "check", video])
                self.assertEqual(rc, 0)
                self.assertIn("FRESH", buf.getvalue())


class TikTokPostGateTest(unittest.TestCase):
    def test_post_does_not_upload_a_video_from_another_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            res = os.path.join(tmp, "result.json")
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                fresh.mark(video)
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4343"}), \
                    mock.patch.object(tiktok_ci, "RESULT", res), \
                    mock.patch.object(tiktok_ci.subprocess, "run") as run:
                rc = tiktok_ci.post(video)
            self.assertEqual(rc, 0)
            run.assert_not_called()
            with open(res, encoding="utf-8") as f:
                saved = json.load(f)
            self.assertTrue(saved.get("skipped"))
            self.assertIn("4242", saved.get("why", ""))

    def test_post_uploads_a_fresh_video_and_shows_size_chunk_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = _video(tmp)
            res = os.path.join(tmp, "result.json")
            fake = mock.Mock(returncode=0, stderr="",
                             stdout="📤 TikTok: الحجم 32 بايت، الحتة 32 بايت، "
                                    "عدد الحتت 1، الأخيرة 32 بايت\n"
                                    "publish_id: v_inbox_file~v2.1\n")
            token = os.path.join(tmp, "tiktok_token.json")
            with open(token, "w", encoding="utf-8") as f:
                f.write("{}")
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "4242"}):
                fresh.mark(video)
                buf = io.StringIO()
                with mock.patch.object(tiktok_ci, "RESULT", res), \
                        mock.patch.object(tiktok_ci, "TOKEN", token), \
                        mock.patch.object(tiktok_ci.subprocess, "run",
                                          return_value=fake), \
                        redirect_stdout(buf):
                    rc = tiktok_ci.post(video)
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("الحجم 32 بايت", out)
            self.assertIn("عدد الحتت 1", out)
            self.assertIn("v_inbox_file~v2.1", out)


if __name__ == "__main__":
    unittest.main()
