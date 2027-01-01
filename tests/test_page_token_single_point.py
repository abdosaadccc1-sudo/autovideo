"""نقطة استخراج واحدة للـPage token: مرة واحدة قبل أي نداء، وكل المسارات عليها.

الخطأ اللي الحالة دي بتغطيه (1 يناير 2027، كاروسيل 15:00):
`code 190 / subcode 2069032 / Page access token required`. الكود كان بياخد
التوكن الخام من الإعداد، وفحص التكرار (أول نداء) بيقع قبل أي استخراج، فالنشر
كان بيقف عند الباب. المطلوب: استخراج واحد في الأول، ولو فشل → سطر واحد صريح
وتوقف نظيف، مفيش نشر نصفي.
"""
import os
import tempfile
import unittest
from unittest import mock

from autovideo import comments
from autovideo.carousel import publish as carousel_publish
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


class _Http:
    """جراف مزيّف: /{page_id} بيرجّع Page token، والباقي بينجح."""

    def __init__(self, page_token="page-token"):
        self.page_token = page_token
        self.gets = []
        self.posts = []

    def get(self, url, params=None, timeout=None, **kw):
        self.gets.append((url, dict(params or {})))
        if url.rstrip("/").endswith("/me/accounts"):
            return _Resp(200, {"data": [{"id": "123", "access_token": self.page_token}]})
        return _Resp(200, {"access_token": self.page_token, "id": "123"})

    def post(self, url, data=None, files=None, timeout=None, **kw):
        self.posts.append((url, dict(data or {})))
        if url.endswith("/photos"):
            return _Resp(200, {"id": "ph-1"})
        if url.endswith("/feed"):
            return _Resp(200, {"id": "123_9"})
        return _Resp(200, {"id": "vid-1"})


class _FailHttp:
    """جراف بيرفض التوكن: 190 «Page access token required»."""

    def __init__(self):
        self.gets = []
        self.posts = []

    def get(self, url, params=None, timeout=None, **kw):
        self.gets.append(url)
        return _Resp(400, {"error": {"code": 190, "message": "Invalid OAuth 2.0 Access Token"}},
                     '{"error":{"code":190,"error_subcode":2069032,'
                     '"message":"Invalid OAuth 2.0 Access Token"}}')

    def post(self, url, data=None, files=None, timeout=None, **kw):
        self.posts.append(url)
        return _Resp(400, {"error": {"code": 190}}, '{"error":{"code":190}}')


class ResolveOnceTests(unittest.TestCase):
    def setUp(self):
        facebook.reset_page_token_cache()
        self.cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}

    def test_the_duplicate_check_and_the_album_share_one_extraction(self):
        """فحص التكرار + الألبوم: استخراج واحد بس، والاتنين بالـPage token."""
        calls = []

        def fake_extract(page_id, token, cfg=None, http=None, log=None):
            calls.append(token)
            return "page-token", "page"

        http = _Http()
        with mock.patch.object(facebook, "_page_token_from_graph", fake_extract), \
             mock.patch("builtins.print", lambda *a, **k: None):
            dupe = carousel_publish.recent_posts(cfg=self.cfg, http=http,
                                                log=lambda *_: None)
            page_id, token = carousel_publish._page(self.cfg)
        self.assertTrue(dupe.get("ok"), dupe)
        self.assertEqual((page_id, token), ("123", "page-token"))
        self.assertEqual(len(calls), 1, "الاستخراج لازم يحصل مرة واحدة لكل تشغيل")
        post_tokens = [p.get("access_token") for u, p in http.gets if u.endswith("/posts")]
        self.assertEqual(post_tokens, ["page-token"])

    def test_the_video_path_uses_the_extracted_token(self):
        tmp = tempfile.mkdtemp()
        video = os.path.join(tmp, "v.mp4")
        with open(video, "wb") as fh:
            fh.write(b"v")
        http = _Http()
        with mock.patch.object(facebook.requests, "get", http.get), \
             mock.patch.object(facebook.requests, "post", http.post), \
             mock.patch("builtins.print", lambda *a, **k: None):
            vid = facebook.upload_facebook({"title": "t"}, video, cfg=self.cfg)
        self.assertEqual(vid, "vid-1")
        self.assertEqual(len(http.posts), 1, "محاولة واحدة، مش محاولة بتوكن مستخدم")
        self.assertEqual(http.posts[0][1].get("access_token"), "page-token")

    def test_a_failed_extraction_stops_before_any_publish(self):
        tmp = tempfile.mkdtemp()
        video = os.path.join(tmp, "v.mp4")
        with open(video, "wb") as fh:
            fh.write(b"v")
        http = _FailHttp()
        printed = []
        with mock.patch.object(facebook.requests, "get", http.get), \
             mock.patch.object(facebook.requests, "post", http.post), \
             mock.patch("builtins.print",
                        lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
            vid = facebook.upload_facebook({"title": "t"}, video, cfg=self.cfg)
        self.assertIsNone(vid)
        self.assertEqual(http.posts, [], "مفيش نشر نصفي لما الاستخراج يفشل")
        lines = [p for p in printed if "FB TOKEN" in p]
        self.assertEqual(len(lines), 1, "سطر واحد صريح، مش سطور متكررة: %r" % (printed,))
        self.assertIn("Page token", lines[0])

    def test_a_missing_config_is_one_clear_line(self):
        printed = []
        with mock.patch("builtins.print",
                        lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
            page_id, token, source = facebook.resolve_page_token({})
        self.assertEqual((page_id, token, source), ("", "", "missing"))
        self.assertEqual(len(printed), 1)
        self.assertIn("fb_page_token", printed[0])

    def test_the_comments_path_uses_the_same_resolved_token(self):
        with mock.patch.object(facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("page-token", "page")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            auth = comments.facebook_auth_from_config(
                {"fb_page_id": "123", "page_token": "user-token"})
        self.assertEqual(auth.access_token, "page-token")
        self.assertEqual(auth.page_id, "123")

    def test_the_comments_path_refuses_a_token_it_cannot_exchange(self):
        with mock.patch.object(facebook, "_page_token_from_graph",
                               lambda page_id, token, cfg=None, http=None, log=None:
                               ("", "التوكن مش Page token")), \
             mock.patch("builtins.print", lambda *a, **k: None):
            with self.assertRaises(comments.CommentsError):
                comments.facebook_auth_from_config(
                    {"fb_page_id": "123", "fb_page_token": "user-token"})


if __name__ == "__main__":
    unittest.main()
