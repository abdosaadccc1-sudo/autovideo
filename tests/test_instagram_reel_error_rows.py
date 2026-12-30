"""ريل إنستجرام: أي مسار بيرجع None لازم يسيب صف خطأ صريح.

قبل ٣٠ ديسمبر كان `upload_instagram_reel` بيرجع None في أربع حالات وبيطبع
IGDBG في اللوج بس. النتيجة: سطر history بيقول ig: null من غير سبب، والـrun
أخضر. ده نفس الفشل الصامت اللي اتصلح في يوتيوب.
"""
import json
import os
import tempfile
import unittest

from autovideo.publish import instagram


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class _Http:
    def __init__(self, create=None, upload=None):
        self.create = create or _Resp(200, {"id": "c1", "uri": "https://up.example/1"})
        self.upload = upload or _Resp(200, {})

    def post(self, url, data=None, headers=None, timeout=None, **kw):
        if url.startswith("https://up.example/"):
            return self.upload
        return self.create


class ReelErrorRowsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.log = os.path.join(self.dir, "upload_errors.jsonl")
        os.environ["AV_UPLOAD_LOG"] = self.log
        from autovideo import upload_log
        self._old = upload_log.UPLOAD_LOG
        upload_log.UPLOAD_LOG = self.log
        self.video = os.path.join(self.dir, "v.mp4")
        with open(self.video, "wb") as fh:
            fh.write(b"v" * 16)

    def tearDown(self):
        from autovideo import upload_log
        upload_log.UPLOAD_LOG = self._old

    def _rows(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def _run(self, http):
        from unittest import mock
        with mock.patch.object(instagram, "resolve_ig_user_id",
                               lambda cfg=None, http=None: ("178", "")), \
             mock.patch.object(instagram.config, "page_token", lambda cfg=None: "tok"), \
             mock.patch("builtins.print", lambda *a, **k: None):
            return instagram.upload_instagram_reel({"title": "ريل"}, self.video,
                                                   {"ig_user_id": "178"}, http=http)

    def test_container_failure_writes_a_row(self):
        self.assertIsNone(self._run(_Http(create=_Resp(400, {}, text="bad"))))
        self.assertEqual(self._rows()[-1]["reason"], "container_failed")

    def test_reply_without_an_id_writes_a_row(self):
        self.assertIsNone(self._run(_Http(create=_Resp(200, {}))))
        self.assertEqual(self._rows()[-1]["reason"], "no_media_id")

    def test_upload_failure_writes_a_row(self):
        self.assertIsNone(self._run(_Http(upload=_Resp(500, {}, text="boom"))))
        self.assertEqual(self._rows()[-1]["reason"], "upload_failed")

    def test_upload_exception_writes_a_row(self):
        class _HttpBoom(_Http):
            def post(self, url, data=None, headers=None, timeout=None, **kw):
                if url.startswith("https://up.example/"):
                    raise RuntimeError("socket")
                return self.create

        self.assertIsNone(self._run(_HttpBoom()))
        self.assertIn("exception", self._rows()[-1]["reason"])

    def test_container_not_ready_writes_a_row(self):
        from unittest import mock

        class _HttpOk(_Http):
            def post(self, url, data=None, headers=None, timeout=None, **kw):
                if url.startswith("https://up.example/"):
                    return self.upload
                return _Resp(200, {"id": "c1", "uri": "https://up.example/1"})

        with mock.patch.object(instagram, "_wait_container_ready",
                               lambda *a, **k: ("in_progress", "IN_PROGRESS")):
            self.assertIsNone(self._run(_HttpOk()))
        self.assertEqual(self._rows()[-1]["reason"], "container_not_ready")


if __name__ == "__main__":
    unittest.main()
