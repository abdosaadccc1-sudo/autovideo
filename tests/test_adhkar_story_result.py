#!/usr/bin/env python3
"""نتيجة ستوري فيسبوك بتتسجل في history.json، مش بتضيع في اللوج."""
import json
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import history
from autovideo.adhkar import auto, publish


class Response:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self.payload = payload or {}
        self.text = text

    def json(self):
        return self.payload


class Http:
    def __init__(self, start=None, upload=None, finish=None):
        self.start = start or Response(200, {"video_id": "v1",
                                             "upload_url": "https://upload.example/v1"})
        self.upload = upload or Response(200, {"success": True})
        self.finish = finish or Response(200, {"success": True})

    def post(self, url, **kwargs):
        # رفع الستوري بقى يبعت بايتس الفيديو خام (data=file) مش multipart،
        # فـdata مش دايمًا dict — لازم نتأكد قبل ما نقرا منها.
        data = kwargs.get("data")
        phase = data.get("upload_phase") if isinstance(data, dict) else None
        if phase == "start":
            return self.start
        if phase == "finish":
            return self.finish
        return self.upload


CFG = {"fb_page_id": "PAGE", "fb_page_token": "TOK"}


class StoryResultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = Path(self.tmp.name) / "v.mp4"
        self.video.write_bytes(b"v" * 10)

    def tearDown(self):
        self.tmp.cleanup()

    def test_success_is_recorded(self):
        res = {}
        ok = publish.upload_facebook_story(str(self.video), CFG, http=Http(),
                                           log=lambda m: None, result=res)
        self.assertTrue(ok)
        self.assertEqual(res["ok"], True)
        self.assertEqual(res["stage"], "finish")
        self.assertFalse(res["skipped"])

    def test_upload_failure_carries_the_reason(self):
        res = {}
        http = Http(upload=Response(400, {}, text='{"error":{"message":"Video Upload Is Missing"}}'))
        ok = publish.upload_facebook_story(str(self.video), CFG, http=http,
                                           log=lambda m: None, result=res)
        self.assertFalse(ok)
        self.assertEqual(res["stage"], "upload")
        self.assertIn("400", res["reason"])
        self.assertIn("Video Upload Is Missing", res["reason"])
        self.assertEqual(auto._story_line(res),
                         "failed: upload: " + res["reason"])

    def test_disabled_route_is_skipped_not_failed(self):
        res = {}
        ok = publish.upload_facebook_story(str(self.video), {}, log=lambda m: None,
                                           result=res)
        self.assertFalse(ok)
        self.assertTrue(res["skipped"])
        self.assertTrue(auto._story_line(res).startswith("skipped: "))

    def test_story_line_shapes(self):
        self.assertIsNone(auto._story_line({}))
        self.assertEqual(auto._story_line({"ok": True}), "ok")
        self.assertEqual(auto._story_line({"ok": False, "stage": "start"}),
                         "failed: start")
        self.assertEqual(auto._story_line({"ok": False, "stage": "start", "reason": "HTTP 500"}),
                         "failed: start: HTTP 500")

    def test_history_row_keeps_the_story_result(self):
        path = str(Path(self.tmp.name) / "history.json")
        history.add({"kind": "adhkar@17:00", "title": "ذكر 12",
                     "fb_story": "failed: upload: HTTP 400"},
                    want={"yt": False, "fb": True, "ig": False, "tt": False},
                    custom={}, path=path)
        rows = json.load(open(path, encoding="utf-8"))
        self.assertEqual(rows[-1]["fb_story"], "failed: upload: HTTP 400")


if __name__ == "__main__":
    unittest.main()
