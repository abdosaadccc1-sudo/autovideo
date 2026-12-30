#!/usr/bin/env python3
"""اختبار رفع ستوري فيسبوك: بايتس خام مع offset وfile_size، مش multipart.

واجهة الرفع بتاعة Meta (rupload.facebook.com) بتقرا الجسم كـ
application/octet-stream وبتاخد offset وfile_size من الهيدرات. الرفع
اللي كان بيستخدم files={"file": f} كان بيبعت multipart من غير الهيدرين،
وMeta بترد: ParameterValidationError: Header Offset not convertable to
unsigned long (٣٠ ديسمبر ٢٠٢٦).

Run from the project directory:
    python tests/test_fb_story_upload.py
    python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from autovideo.adhkar import publish
from autovideo.publish import facebook as fb_mod


class FakeResponse:
    def __init__(self, code=200, payload=None, text=""):
        self.status_code = code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class FakeHttp:
    """بديل requests: بيسجّل كل نداء، وبيقرا جسم الملف الخام وقت النداء."""

    def __init__(self, upload_code=200):
        self.calls = []
        self.upload_code = upload_code
        self.body_bytes = None

    def post(self, url, **kwargs):
        data = kwargs.get("data")
        if hasattr(data, "read"):
            self.body_bytes = data.read()
        self.calls.append({"url": url, **kwargs})
        if url.endswith("video_stories"):
            if isinstance(data, dict) and data.get("upload_phase") == "start":
                return FakeResponse(200, {"video_id": "vid1",
                                          "upload_url": "https://upload.invalid/u"})
            return FakeResponse(200, {})
        return FakeResponse(self.upload_code, {}, text="bad upload")


class FacebookStoryUploadTests(unittest.TestCase):
    def setUp(self):
        self._orig_disabled = fb_mod.FACEBOOK_DISABLED
        fb_mod.FACEBOOK_DISABLED = False
        self.tmp = tempfile.TemporaryDirectory()
        self.video = os.path.join(self.tmp.name, "v.mp4")
        self.payload = b"x" * 2048
        with open(self.video, "wb") as f:
            f.write(self.payload)
        self.cfg = {"fb_page_id": "PAGE1", "fb_page_token": "TOK1"}

    def tearDown(self):
        fb_mod.FACEBOOK_DISABLED = self._orig_disabled
        self.tmp.cleanup()

    def _run(self, upload_code=200):
        http = FakeHttp(upload_code)
        result = {}
        ok = publish.upload_facebook_story(self.video, self.cfg, http=http,
                                           log=lambda *a, **k: None, result=result)
        return http, ok, result

    def test_upload_sends_raw_bytes_with_offset_and_file_size(self):
        http, ok, _ = self._run()
        self.assertTrue(ok)
        self.assertEqual(len(http.calls), 3, "start ثم رفع الملف ثم finish")
        upload = http.calls[1]
        self.assertEqual(upload["url"], "https://upload.invalid/u")
        # مش multipart: مفيش files، والجسم ملف خام
        self.assertNotIn("files", upload)
        self.assertNotIsInstance(upload["data"], dict)
        self.assertEqual(http.body_bytes, self.payload)
        self.assertEqual(upload["headers"]["offset"], "0")
        self.assertEqual(upload["headers"]["file_size"], str(len(self.payload)))
        self.assertEqual(upload["headers"]["Content-Type"], "application/octet-stream")
        self.assertEqual(upload["headers"]["Authorization"], "OAuth TOK1")

    def test_finish_is_not_called_when_the_upload_fails(self):
        http, ok, result = self._run(upload_code=400)
        self.assertFalse(ok)
        self.assertEqual(result.get("stage"), "upload")
        phases = [c["data"].get("upload_phase") for c in http.calls
                  if isinstance(c.get("data"), dict)]
        self.assertNotIn("finish", phases)


if __name__ == "__main__":
    unittest.main(verbosity=2)
