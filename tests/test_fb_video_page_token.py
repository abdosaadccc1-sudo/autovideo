"""فيديو فيسبوك: التوكن ممكن يكون توكن مستخدم، فبنستخرج Page token ونعيد مرة.

جراف بيرفض رفع الفيديو على صفحة بتوكن مستخدم بـ403 «publish_actions مهجورة»
أو 400/190/#100، وده اللي كان بيتسجل «Facebook rejection/uncertain response»
من غير سبب واضح.
"""
import os
import tempfile
import unittest
from unittest import mock

from autovideo.publish import facebook


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        return self._payload


class _TokenErrorResp(_Resp):
    def __init__(self):
        super().__init__(
            status_code=403, payload={"error": {"message": "(#200) publish_actions"}},
            text='{"error":{"message":"(#200) The permission(s) publish_actions are not '
                 'available. It has been deprecated."}}')


class FacebookVideoTokenTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.video = os.path.join(self.dir, "v.mp4")
        with open(self.video, "wb") as fh:
            fh.write(b"video-bytes")
        from autovideo import upload_log
        self._old = upload_log.UPLOAD_LOG
        upload_log.UPLOAD_LOG = os.path.join(self.dir, "upload_errors.jsonl")
        self._notify = mock.patch.object(facebook, "notify_upload_failure", lambda *a, **k: None)
        self._notify.start()

    def tearDown(self):
        from autovideo import upload_log
        upload_log.UPLOAD_LOG = self._old
        self._notify.stop()

    def _errors(self):
        path = os.path.join(self.dir, "upload_errors.jsonl")
        if not os.path.exists(path):
            return []
        import json
        with open(path, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def test_a_user_token_is_swapped_and_the_upload_retried(self):
        job = {"title": "فيديو"}
        cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}
        posts, gets = [], []

        def fake_post(url, data=None, files=None, timeout=None):
            posts.append(dict(data or {}))
            if len(posts) == 1:
                return _TokenErrorResp()
            return _Resp(200, {"id": "fb-vid-1"})

        def fake_get(url, params=None, timeout=None, **kw):
            gets.append(url)
            return _Resp(200, {"access_token": "page-token", "id": "123"})

        with mock.patch.object(facebook.requests, "post", fake_post), \
             mock.patch.object(facebook.requests, "get", fake_get), \
             mock.patch("builtins.print", lambda *a, **k: None):
            vid = facebook.upload_facebook(job, self.video, cfg=cfg)
        self.assertEqual(vid, "fb-vid-1")
        self.assertEqual(job.get("fb_video_id"), "fb-vid-1")
        self.assertEqual([p.get("access_token") for p in posts], ["user-token", "page-token"])
        self.assertTrue(gets, "لازم يستخرج Page token قبل إعادة المحاولة")

    def test_a_token_that_cannot_be_swapped_fails_with_a_clear_reason(self):
        job = {"title": "فيديو"}
        cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}

        with mock.patch.object(facebook.requests, "post", lambda *a, **k: _TokenErrorResp()), \
             mock.patch.object(facebook.requests, "get", lambda *a, **k: _TokenErrorResp()), \
             mock.patch("builtins.print", lambda *a, **k: None):
            vid = facebook.upload_facebook(job, self.video, cfg=cfg)
        self.assertIsNone(vid)
        self.assertEqual(self._errors()[-1]["reason"], "not_a_page_token")


if __name__ == "__main__":
    unittest.main()
