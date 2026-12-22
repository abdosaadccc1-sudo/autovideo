#!/usr/bin/env python3
"""report_views: قائمة الرفع بتاعة القناة، الجلب بالجملة، والفشل الواضح.

مفيش شبكة هنا: الـhttp بيتبدل بكائن وهمي.
"""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

import report_views as R

HEADERS = {"Authorization": "Bearer test"}


class Resp:
    def __init__(self, code, payload):
        self.status_code = code
        self._p = payload
        self.text = json.dumps(payload)[:200]

    def json(self):
        return self._p


class Fake:
    """يوتيوب وهمي: قناة + قائمة رفع بصفحتين + فيديوهات."""

    def __init__(self, code=200, uploads=120):
        self.calls = []
        self.code = code
        self.uploads = uploads

    def get(self, url, params=None, headers=None, timeout=None):
        params = dict(params or {})
        what = url.rsplit("/", 1)[-1]
        self.calls.append((what, params))
        if self.code != 200:
            return Resp(self.code, {"error": {"code": self.code, "message": "denied"}})
        if what == "channels":
            return Resp(200, {"items": [{
                "snippet": {"title": "قناتي"},
                "statistics": {"subscriberCount": "1234", "viewCount": "99999"},
                "contentDetails": {"relatedPlaylists": {"uploads": "UU123"}}}]})
        if what == "playlistItems":
            start = int(params.get("pageToken") or 0)
            chunk = list(range(start, min(start + 50, self.uploads)))
            body = {"items": [{"contentDetails": {"videoId": "v%03d" % i}} for i in chunk]}
            if chunk and chunk[-1] + 1 < self.uploads:
                body["nextPageToken"] = str(chunk[-1] + 1)
            return Resp(200, body)
        if what == "videos":
            ids = params["id"].split(",")
            items = [{"id": v,
                      "snippet": {"title": "فيديو " + v,
                                  "publishedAt": "2026-12-%02dT10:00:00Z" % (1 + i % 28)},
                      "statistics": {"viewCount": "100", "likeCount": "7",
                                     "commentCount": "3"}}
                     for i, v in enumerate(ids)]
            return Resp(200, {"items": items})
        return Resp(404, {"error": {"message": "unknown endpoint"}})


class HistoryTests(unittest.TestCase):
    def write(self, rows):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "history.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        return path

    def test_dedupes_and_skips_empty(self):
        path = self.write([{"yt": "a", "topic": "قصص الأنبياء"}, {"yt": "b"},
                           {"yt": None}, {"yt": "a"}])
        self.assertEqual(R.history_ids(path), ["a", "b"])
        self.assertEqual(R.history_map(path)["a"], "قصص الأنبياء")

    def test_missing_file_is_empty(self):
        self.assertEqual(R.history_ids("/nope/history.json"), [])
        self.assertEqual(R.history_map("/nope/history.json"), {})


class FetchTests(unittest.TestCase):
    def test_upload_ids_follow_pagination(self):
        http = Fake(uploads=120)
        ids = R.fetch_upload_ids("UU123", HEADERS, http)
        self.assertEqual(len(ids), 120)
        self.assertEqual(len(http.calls), 3)          # ٥٠ + ٥٠ + ٢٠

    def test_videos_are_batched_by_fifty(self):
        http = Fake()
        items = R.fetch_videos(["v%03d" % i for i in range(120)], HEADERS, http)
        self.assertEqual(len(items), 120)
        self.assertEqual([len(c[1]["id"].split(",")) for c in http.calls], [50, 50, 20])

    def test_missing_scope_stops_loudly(self):
        with self.assertRaises(SystemExit) as cm:
            R.fetch_videos(["a"], HEADERS, Fake(code=403))
        self.assertIn("youtube.readonly", str(cm.exception))

    def test_uploads_playlist_missing_is_reported(self):
        self.assertIsNone(R.uploads_playlist({"contentDetails": {}}))
        self.assertIsNone(R.uploads_playlist(None))


class ReportTests(unittest.TestCase):
    def test_report_has_numbers_topics_and_totals(self):
        http = Fake()
        items = R.fetch_videos(["a", "b"], HEADERS, http)
        text = R.build_report(items, R.fetch_channel(HEADERS, http),
                              {"a": "قصص الأنبياء"}, "قائمة الرفع")
        self.assertIn("المشتركون: 1234", text)
        self.assertIn("| فيديو a | قصص الأنبياء |", text)
        self.assertIn("إجمالي مشاهدات الفيديوهات دي: 200", text)
        self.assertIn("إجمالي الإعجابات: 14", text)

    def test_empty_list_says_so(self):
        self.assertIn("مفيش فيديوهات", R.build_report([], None))

    def test_main_defaults_to_the_whole_channel(self):
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "history.json"), "w", encoding="utf-8") as f:
            json.dump([{"yt": "v001", "topic": "السيرة"}], f, ensure_ascii=False)
        http = Fake(uploads=3)
        self.assertEqual(R.main([], http=http, base=tmp, headers=HEADERS), 0)
        with open(os.path.join(tmp, R.REPORT), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("عدد الفيديوهات في التقرير: 3", text)
        self.assertIn("قائمة الرفع", text)
        self.assertIn("السيرة", text)
        self.assertIn("playlistItems", [c[0] for c in http.calls])

    def test_history_flag_stays_history_only(self):
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "history.json"), "w", encoding="utf-8") as f:
            json.dump([{"yt": "v001"}], f)
        http = Fake(uploads=3)
        self.assertEqual(R.main(["--history"], http=http, base=tmp, headers=HEADERS), 0)
        with open(os.path.join(tmp, R.REPORT), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("عدد الفيديوهات في التقرير: 1", text)
        self.assertNotIn("playlistItems", [c[0] for c in http.calls])


if __name__ == "__main__":
    unittest.main()
