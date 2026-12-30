"""فشل الكاروسيل لازم يسيب صف في upload_errors.jsonl، مش في /tmp بس."""
import json
import os
import tempfile
import unittest

from autovideo.carousel import auto


class CarouselErrorRowsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.log = os.path.join(self.dir, "upload_errors.jsonl")
        os.environ["AV_UPLOAD_LOG"] = self.log
        from autovideo import upload_log
        self._old = upload_log.UPLOAD_LOG
        upload_log.UPLOAD_LOG = self.log
        from autovideo import history
        self._old_hist = history.HIST_FILE
        history.HIST_FILE = os.path.join(self.dir, "history.json")

    def tearDown(self):
        from autovideo import upload_log, history
        upload_log.UPLOAD_LOG = self._old
        history.HIST_FILE = self._old_hist

    def _rows(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def _write(self, out):
        auto.write_result(out, path=os.path.join(self.dir, "res.json"),
                          log=lambda *_: None)

    def test_a_facebook_failure_is_recorded(self):
        self._write({"publish": {"ok": False, "dry_run": False,
                                 "error": {"message": "album refused"}},
                     "instagram": [], "slides": [], "slot_hour": 15, "title": "ت"})
        rows = self._rows()
        self.assertEqual(rows[-1]["platform"], "carousel")
        self.assertEqual(rows[-1]["reason"], "publish_failed")

    def test_an_instagram_failure_is_recorded(self):
        self._write({"publish": {"ok": True, "dry_run": False,
                                 "post_id": "p_1", "permalink": "u"},
                     "instagram": [{"ok": False, "error": {"message": "9007"}}],
                     "slides": [], "slot_hour": 15, "title": "ت"})
        rows = self._rows()
        self.assertEqual(rows[-1]["platform"], "carousel_ig")
        self.assertIn("9007", rows[-1]["body"])

    def test_a_dry_run_writes_nothing(self):
        self._write({"publish": {"ok": True, "dry_run": True}, "instagram": [],
                     "slides": [], "slot_hour": 15, "title": "ت"})
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
