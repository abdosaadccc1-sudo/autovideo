"""كاروسيل فيسبوك: توكن المستخدم بيتبدل بـPage token قبل الرفع.

جراف بيرفض رفع صورة على صفحة بتوكن مستخدم بـ403 «publish_actions مهجورة»
أو 190/100. الكاروسيل كان بيرفع بالتوكن زي ما هو، فكان بيقع بنفس الرفض.
"""
import os
import tempfile
import unittest
from unittest import mock

from autovideo.carousel import publish as carousel_publish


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


def _token_error_resp():
    return _Resp(403, {"error": {"message": "(#200) publish_actions"}},
                 '{"error":{"message":"(#200) publish_actions are not available."}}')


class _Http:
    def __init__(self, photos):
        self.photos = list(photos)   # ردود /photos بالترتيب
        self.posts = []
        self.gets = []

    def post(self, url, data=None, files=None, timeout=None, **kw):
        self.posts.append((url, dict(data or {})))
        if url.endswith("/photos"):
            return self.photos.pop(0)
        return _Resp(200, {"id": "page_1_post_2"})

    def get(self, url, params=None, timeout=None, **kw):
        self.gets.append((url, params or {}))
        return _Resp(200, {"access_token": "page-token", "id": "123"})


class CarouselPageTokenTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.paths = []
        for i in range(2):
            path = os.path.join(self.dir, "s%d.jpg" % i)
            with open(path, "wb") as fh:
                fh.write(b"img")
            self.paths.append(path)
        self.cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}

    def test_a_user_token_is_swapped_and_the_upload_retried(self):
        http = _Http([_token_error_resp(), _Resp(200, {"id": "ph-1"}),
                      _Resp(200, {"id": "ph-2"})])
        with mock.patch.object(carousel_publish.facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("page-token", "page")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            rep = carousel_publish.facebook_album(
                {"quote_text": "حكمة"}, self.paths, cfg=self.cfg, http=http,
                log=lambda *_: None, dry_run=False)
        self.assertTrue(rep.get("ok"), rep)
        self.assertEqual(rep.get("photo_ids"), ["ph-1", "ph-2"])
        tokens = [d.get("access_token") for u, d in http.posts if u.endswith("/photos")]
        self.assertEqual(tokens, ["user-token", "page-token", "page-token"])
        feed = [d for u, d in http.posts if u.endswith("/feed")]
        self.assertEqual(feed[0].get("access_token"), "page-token")

    def test_a_token_that_cannot_be_swapped_reports_the_reason(self):
        http = _Http([_token_error_resp()])
        with mock.patch.object(carousel_publish.facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("", "التوكن مش Page token")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            rep = carousel_publish.facebook_album(
                {"quote_text": "حكمة"}, self.paths, cfg=self.cfg, http=http,
                log=lambda *_: None, dry_run=False)
        self.assertFalse(rep.get("ok"))
        self.assertIn("Page token", str(rep.get("error")))
        self.assertFalse([u for u, d in http.posts if u.endswith("/feed")])


if __name__ == "__main__":
    unittest.main()
