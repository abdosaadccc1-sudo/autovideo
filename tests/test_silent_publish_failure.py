"""الفشل الصامت: رفع بيرجع من غير id لازم يسيب صف خطأ، والسجل مايبقاش دليل كدّاب.

الخلفية (٣٠ ديسمبر ٢٠٢٦): سلوت ٠٥:٣٠ أذكار نشر على يوتيوب وفيسبوك وإنستجرام،
والـrun طلع أخضر، وسطر history.json اتكتب بمعرّفات فاضية كلها. يعني السجل
قال «مفيش نشر» واللوج قال «نشر»، ومحدش عرف الحقيقة غير بعد ما اتقرا اللوج.
"""
import json
import os
import tempfile
import unittest

from tests import helpers  # noqa: F401  (بيظبط مسارات الملفات المؤقتة)

from autovideo import history, upload_log
from autovideo.adhkar import publish as adhkar_publish


def _rows():
    path = os.environ["AV_UPLOAD_LOG"]
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


class YouTubeNoIdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(delete=False)
        self.tmp.close()
        os.environ["AV_UPLOAD_LOG"] = self.tmp.name
        upload_log.UPLOAD_LOG = self.tmp.name

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_no_id_writes_error_row(self):
        import autovideo.publish.youtube as yt

        orig = yt.upload_youtube
        yt.upload_youtube = lambda *a, **k: None
        try:
            out = adhkar_publish.publish_youtube("/tmp/x.mp4", "عنوان", "وصف",
                                                 log=lambda *_: None)
        finally:
            yt.upload_youtube = orig
        self.assertIsNone(out)
        rows = _rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["platform"], "youtube")
        self.assertEqual(rows[0]["reason"], "no_video_id")

    def test_exception_writes_error_row(self):
        import autovideo.publish.youtube as yt

        def boom(*a, **k):
            raise RuntimeError("quota")

        orig = yt.upload_youtube
        yt.upload_youtube = boom
        try:
            out = adhkar_publish.publish_youtube("/tmp/x.mp4", "عنوان", "وصف",
                                                 log=lambda *_: None)
        finally:
            yt.upload_youtube = orig
        self.assertIsNone(out)
        rows = _rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("exception", rows[0]["reason"])
        self.assertIn("quota", rows[0]["body"])


class HistoryWithoutIdsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="av-hist-")
        self.hist = os.path.join(self.dir, "history.json")
        self.log = os.path.join(self.dir, "upload_errors.jsonl")
        os.environ["AV_UPLOAD_LOG"] = self.log
        upload_log.UPLOAD_LOG = self.log

    def test_row_without_any_id_is_flagged(self):
        ok = history.add({"kind": "adhkar@05:30", "title": "أذكار - الذكر 1",
                          "hist_id": 42},
                         want={"yt": True, "fb": False, "ig": False, "tt": False},
                         custom={}, path=self.hist)
        self.assertTrue(ok)
        with open(self.hist, encoding="utf-8") as fh:
            row = json.load(fh)[-1]
        self.assertEqual(row["ids_missing"], ["yt"])
        with open(self.log, encoding="utf-8") as fh:
            err = json.loads(fh.readline())
        self.assertEqual(err["reason"], "publish_id_missing")

    def test_row_with_id_is_not_flagged(self):
        ok = history.add({"kind": "adhkar@05:30", "title": "أذكار - الذكر 1",
                          "hist_id": 43, "video_id": "abc123"},
                         want={"yt": True, "fb": False, "ig": False, "tt": False},
                         custom={}, path=self.hist)
        self.assertTrue(ok)
        with open(self.hist, encoding="utf-8") as fh:
            row = json.load(fh)[-1]
        self.assertNotIn("ids_missing", row)
        self.assertEqual(row["yt"], "abc123")
        self.assertFalse(os.path.exists(self.log))


if __name__ == "__main__":
    unittest.main()
