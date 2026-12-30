"""الكاروسيل لازم يسيب صف في history.json، وإلا مفيش دليل نشر في السجل.

الخلفية (٣٠ ديسمبر ٢٠٢٦): سلوت ١٥:٠٠ كاروسيل نشر ألبوم فيسبوك وكاروسيل
إنستجرام، والـrun طلع أخضر، وhistory.json مافيهوش أي صف للكاروسيل خالص.
"""
import json
import os
import tempfile
import unittest

from tests import helpers  # noqa: F401  (بيحوّل ملفات الإنتاج لمجلد مؤقت)

from autovideo.carousel import auto


class CarouselHistoryRecordTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="av-carousel-")
        self.hist = os.path.join(self.dir, "history.json")
        os.environ["AV_HISTORY_FILE"] = self.hist
        from autovideo import history
        self._old_hist = history.HIST_FILE
        history.HIST_FILE = self.hist

    def tearDown(self):
        from autovideo import history
        history.HIST_FILE = self._old_hist

    def _rows(self):
        if not os.path.exists(self.hist):
            return []
        with open(self.hist, encoding="utf-8") as fh:
            return json.load(fh)

    def test_published_carousel_writes_row(self):
        out = {"publish": {"ok": True, "dry_run": False,
                           "post_id": "1501302406393224_122120680137558307",
                           "permalink": "https://www.facebook.com/x"},
               "instagram": [{"ok": True, "media_id": "18666165565023437"}],
               "slides": ["a", "b"], "slot_hour": 15, "title": "آية وتفسير"}
        auto.write_result(out, path=os.path.join(self.dir, "res.json"),
                          log=lambda *_: None)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row["kind"], "carousel@15:00")
        self.assertEqual(row["fb"], "1501302406393224_122120680137558307")
        self.assertEqual(row["ig"], "18666165565023437")

    def test_dry_run_writes_nothing(self):
        out = {"publish": {"ok": True, "dry_run": True}, "instagram": [],
               "slides": [], "slot_hour": 15, "title": "ت"}
        auto.write_result(out, path=os.path.join(self.dir, "res.json"),
                          log=lambda *_: None)
        self.assertEqual(self._rows(), [])

    def test_failed_publish_writes_nothing(self):
        out = {"publish": {"ok": False, "dry_run": False,
                           "error": {"message": "x"}},
               "instagram": [], "slides": [], "slot_hour": 15, "title": "ت"}
        auto.write_result(out, path=os.path.join(self.dir, "res.json"),
                          log=lambda *_: None)
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
