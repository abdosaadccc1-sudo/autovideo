#!/usr/bin/env python3
"""report_views: قراءة معرّفات الفيديو من history.json، الجلب بالجملة، والفشل الواضح.

مفيش شبكة هنا: الـhttp بيتبدل بكائن وهمي.
"""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.legacy import report_views as R


class Resp:
    def __init__(self, code, payload):
        self.status_code = code
        self._p = payload
        self.text = json.dumps(payload)[:200]

    def json(self):
        return self._p


class Fake:
    def __init__(self, code=200):
        self.calls = []
        self.code = code

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url.rsplit("/", 1)[-1], dict(params or {})))
        if self.code != 200:
            return Resp(self.code, {"error": {"code": self.code, "message": "denied"}})
        if url.endswith("/videos"):
            items = [{"id": v,
                      "snippet": {"title": "فيديو " + v,
                                  "publishedAt": "2026-12-%02dT10:00:00Z" % (1 + i % 28)},
                      "statistics": {"viewCount": "100", "likeCount": "7",
                                     "commentCount": "3"}}
                     for i, v in enumerate(params["id"].split(","))]
            return Resp(200, {"items": items})
        return Resp(200, {"items": [{"snippet": {"title": "قناتي"},
                                     "statistics": {"subscriberCount": "1234",
                                                    "viewCount": "99999"}}]})


HEADERS = {"Authorization": "Bearer test"}


class HistoryIdsTests(unittest.TestCase):
    def test_dedupes_and_skips_empty(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "history.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump([{"yt": "a"}, {"yt": "b"}, {"yt": None}, {"yt": "a"}, {}], f)
        self.assertEqual(R.history_ids(path), ["a", "b"])

    def test_missing_file_is_empty(self):
        self.assertEqual(R.history_ids("/nope/history.json"), [])


class FetchTests(unittest.TestCase):
    def test_batches_of_fifty(self):
        http = Fake()
        items = R.fetch_videos(["v%03d" % i for i in range(120)], HEADERS, http)
        self.assertEqual(len(items), 120)
        self.assertEqual([len(c[1]["id"].split(",")) for c in http.calls], [50, 50, 20])

    def test_missing_scope_stops_loudly(self):
        with self.assertRaises(SystemExit) as cm:
            R.fetch_videos(["a"], HEADERS, Fake(code=403))
        self.assertIn("youtube.readonly", str(cm.exception))


class ReportTests(unittest.TestCase):
    def test_report_has_numbers_and_totals(self):
        http = Fake()
        items = R.fetch_videos(["a", "b"], HEADERS, http)
        text = R.build_report(items, R.fetch_channel(HEADERS, http))
        self.assertIn("المشتركون: 1234", text)
        self.assertIn("| فيديو a |", text)
        self.assertIn("إجمالي مشاهدات الفيديوهات دي: 200", text)
        self.assertIn("إجمالي الإعجابات: 14", text)

    def test_empty_list_says_so(self):
        self.assertIn("مفيش فيديوهات", R.build_report([], None))

    def test_main_writes_the_file(self):
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "history.json"), "w", encoding="utf-8") as f:
            json.dump([{"yt": "a"}], f)
        # الـFake مالوش contentDetails.relatedPlaylists، فالمسار الافتراضي
        # بيقف صح؛ بنختبر مسار --history اللي مكتوب في رسالة الخطأ نفسها.
        self.assertEqual(R.main(["--history"], http=Fake(), base=tmp, headers=HEADERS), 0)
        self.assertTrue(os.path.exists(os.path.join(tmp, R.REPORT)))


if __name__ == "__main__":
    unittest.main()
