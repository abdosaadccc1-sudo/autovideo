"""كاروسيل فيسبوك: الـPage token بيتستخرج مرة واحدة قبل أي نداء.

جراف بيرفض أي بوست على صفحة بتوكن مستخدم بـ190/subcode 2069032 «Page access
token required» أو 403 «publish_actions مهجورة». الكاروسيل كان بيقع في فحص
التكرار قبل ما يوصل لأي استخراج، فدلوقتي الاستخراج بيحصل في _page مرة واحدة
(facebook.resolve_page_token) وكل المسارات بتستخدم الناتج.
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
        carousel_publish.facebook.reset_page_token_cache()
        self.dir = tempfile.mkdtemp()
        self.paths = []
        for i in range(2):
            path = os.path.join(self.dir, "s%d.jpg" % i)
            with open(path, "wb") as fh:
                fh.write(b"img")
            self.paths.append(path)
        self.cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}

    def test_a_user_token_is_swapped_before_the_first_upload(self):
        http = _Http([_Resp(200, {"id": "ph-1"}), _Resp(200, {"id": "ph-2"})])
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
        self.assertEqual(tokens, ["page-token", "page-token"],
                         "مفيش رفع بتوكن المستخدم خالص")
        feed = [d for u, d in http.posts if u.endswith("/feed")]
        self.assertEqual(feed[0].get("access_token"), "page-token")

    def test_a_token_that_cannot_be_swapped_reports_the_reason(self):
        http = _Http([_Resp(200, {"id": "ph-1"})])
        with mock.patch.object(carousel_publish.facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("", "التوكن مش Page token")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            rep = carousel_publish.facebook_album(
                {"quote_text": "حكمة"}, self.paths, cfg=self.cfg, http=http,
                log=lambda *_: None, dry_run=False)
        self.assertFalse(rep.get("ok"))
        self.assertIn("Page token", str(rep.get("error")))
        self.assertFalse(http.posts, "مفيش رفع خالص لما الاستخراج يفشل")

    def test_the_duplicate_check_also_gets_the_page_token(self):
        """فحص التكرار هو أول نداء في الكاروسيل، وكان هو اللي بيقع بـ190."""
        http = _Http([])
        with mock.patch.object(carousel_publish.facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("page-token", "page")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            rep = carousel_publish.recent_posts(cfg=self.cfg, http=http,
                                                log=lambda *_: None)
        self.assertTrue(rep.get("ok"), rep)
        tokens = [p.get("access_token") for u, p in http.gets if u.endswith("/posts")]
        self.assertEqual(tokens, ["page-token"])


if __name__ == "__main__":
    unittest.main()
