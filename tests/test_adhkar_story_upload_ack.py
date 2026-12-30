"""Regression tests for Facebook Story upload acknowledgement."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from autovideo.adhkar import publish


class Response:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self.payload = payload or {}
        self.text = text

    def json(self):
        return self.payload


class Http:
    def __init__(self, upload_status=200):
        self.upload_status = upload_status
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        # رفع الملف بقى يبعت بايتس خام (data=file) مش multipart، فـdata مش
        # دايمًا dict. من غير الحماية دي الفيك بيرمي AttributeError وبيخفي
        # الفرق بين فشل الرفع وفشل الـack.
        _data = kwargs.get("data")
        _phase = _data.get("upload_phase") if isinstance(_data, dict) else None
        if _phase == "start":
            return Response(200, {"video_id": "story-1",
                                  "upload_url": "https://upload.example/story-1"})
        if url.startswith("https://upload.example/"):
            return Response(self.upload_status, text="upload response")
        if _phase == "finish":
            return Response(200)
        raise AssertionError("unexpected Facebook Story request: %s" % url)


class FacebookStoryUploadAckTests(unittest.TestCase):
    def setUp(self):
        self.enabled = mock.patch.object(publish.facebook, "enabled_for", return_value=True)
        self.enabled.start()
        self.addCleanup(self.enabled.stop)

    def test_finish_is_not_called_when_file_upload_fails(self):
        http = Http(upload_status=400)
        logs = []
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "story.mp4"
            video.write_bytes(b"video")
            ok = publish.upload_facebook_story(
                str(video), {"fb_page_id": "page", "fb_page_token": "token"},
                http=http, log=logs.append)

        self.assertFalse(ok)
        self.assertEqual(len(http.calls), 2, "start + upload only; finish must not run")
        self.assertTrue(any("file upload failed" in line.lower() for line in logs))

    def test_finish_runs_only_after_successful_file_upload(self):
        http = Http(upload_status=200)
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "story.mp4"
            video.write_bytes(b"video")
            ok = publish.upload_facebook_story(
                str(video), {"fb_page_id": "page", "fb_page_token": "token"},
                http=http, log=lambda line: None)

        self.assertTrue(ok)
        self.assertEqual(len(http.calls), 3)
        self.assertEqual(http.calls[-1][1]["data"]["upload_phase"], "finish")


if __name__ == "__main__":
    unittest.main(verbosity=2)
