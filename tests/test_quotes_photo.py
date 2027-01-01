"""الحكمة: صورة على فيسبوك مباشرة، وصورة على إنستجرام برابط من الريبو.

إنستجرام بيجيب الصورة من رابط عام، وكل استضافة مجانية بترفض رفع السيرفر
(litterbox 500، catbox 412، envs.sh 404، 0x0.st 503). فالصورة بتروح لفيسبوك
multipart بالتوكن الموجود، وإنستجرام بيتخطى بسطر بيقول السبب. التخطي
المقصود مش فشل، ومش بيحمر التشغيل.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from autovideo.publish import facebook, instagram
from autovideo.quotes import auto


class _TokenR:
    """رد /{page_id}?fields=access_token: توكن صفحة جاهز."""

    ok = True
    status_code = 200
    text = ""

    def json(self):
        return {"access_token": "page-token", "id": "123"}


class FacebookPhotoTests(unittest.TestCase):
    def setUp(self):
        facebook.reset_page_token_cache()

    def test_the_quotes_route_is_allowed(self):
        self.assertTrue(facebook.enabled_for("quotes"))

    def test_a_quote_photo_goes_up_directly_without_a_public_url(self):
        job = {"quote_text": "الصبر مفتاح الفرج"}
        cfg = {"fb_page_id": "123", "fb_page_token": "tok"}
        posted = {}

        class _R:
            ok = True

            def json(self):
                return {"id": "photo-1"}

        def fake_post(url, data=None, files=None, timeout=None):
            posted["url"] = url
            posted["data"] = data
            posted["files"] = list((files or {}).keys())
            return _R()

        gets = []

        def fake_get(url, params=None, timeout=None, **kw):
            # نقطة الاستخراج الواحدة بتتحقق من التوكن قبل أي رفع، فده النداء
            # الوحيد المسموح قبل البوست.
            gets.append(url)
            return _TokenR()

        printed = []
        with mock.patch.object(facebook.requests, "post", fake_post), \
             mock.patch.object(facebook.requests, "get", fake_get):
            with mock.patch("builtins.print",
                            lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
                pid = facebook.upload_facebook_photo(job, __file__, cfg=cfg, route="quotes")
        self.assertEqual(pid, "photo-1")
        self.assertTrue(posted["url"].endswith("/123/photos"), posted["url"])
        self.assertIn("source", posted["files"])
        self.assertFalse([p for p in printed if "SKIPPED by configuration" in p], printed)

    def test_a_user_token_is_swapped_before_the_first_post(self):
        """توكن مستخدم: الاستخراج بيحصل قبل أول بوست، مش بعده بمحاولة تانية."""
        job = {"quote_text": "الصبر مفتاح الفرج"}
        cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}
        posts, gets = [], []

        class _R:
            def __init__(self, ok, payload=None, status_code=200, text=""):
                self.ok = ok
                self._payload = payload or {}
                self.status_code = status_code
                self.text = text

            def json(self):
                return self._payload

        def fake_post(url, data=None, files=None, timeout=None):
            posts.append(dict(data or {}))
            return _R(True, {"id": "photo-2"})

        def fake_get(url, params=None, timeout=None, **kw):
            gets.append(url)
            return _R(True, {"access_token": "page-token", "id": "123"})

        printed = []
        with mock.patch.object(facebook.requests, "post", fake_post), \
             mock.patch.object(facebook.requests, "get", fake_get), \
             mock.patch("builtins.print",
                        lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
            pid = facebook.upload_facebook_photo(job, __file__, cfg=cfg, route="quotes")
        self.assertEqual(pid, "photo-2")
        self.assertEqual(len(posts), 1, "بوست واحد بس: مفيش محاولة بتوكن مستخدم")
        self.assertEqual(posts[0]["access_token"], "page-token")
        self.assertTrue(gets, "لازم يستخرج Page token قبل أول بوست")

    def test_a_token_that_cannot_be_swapped_fails_with_a_clear_reason(self):
        job = {"quote_text": "الصبر"}
        cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}

        class _R:
            ok = False
            status_code = 403
            text = '{"error":{"message":"(#200) publish_actions are not available."}}'

            def json(self):
                return {}

        printed = []
        with mock.patch.object(facebook.requests, "post", lambda *a, **k: _R()), \
             mock.patch.object(facebook.requests, "get", lambda *a, **k: _R()), \
             mock.patch("builtins.print",
                        lambda *a, **k: printed.append(" ".join(str(x) for x in a))):
            pid = facebook.upload_facebook_photo(job, __file__, cfg=cfg, route="quotes")
        self.assertIsNone(pid)
        self.assertTrue([p for p in printed if "Page token" in p], printed)

    def test_a_failed_extraction_never_posts(self):
        """الاستخراج فشل → توقف نظيف: مفيش نشر نصفي بتوكن المستخدم."""
        job = {"quote_text": "الصبر"}
        cfg = {"fb_page_id": "123", "fb_page_token": "user-token"}
        posts = []

        class _R:
            ok = False
            status_code = 403
            text = '{"error":{"message":"(#200) publish_actions are not available."}}'

            def json(self):
                return {}

        with mock.patch.object(facebook.requests, "post",
                               lambda *a, **k: posts.append(1) or _R()), \
             mock.patch.object(facebook.requests, "get", lambda *a, **k: _R()), \
             mock.patch("builtins.print", lambda *a, **k: None):
            pid = facebook.upload_facebook_photo(job, __file__, cfg=cfg, route="quotes")
        self.assertIsNone(pid)
        self.assertEqual(posts, [], "مفيش أي بوست لما الاستخراج يفشل")


class InstagramSkipTests(unittest.TestCase):
    def test_the_skip_line_names_the_reason(self):
        line = instagram.PHOTO_HOST_UNAVAILABLE
        self.assertIn("public image URL", line)
        self.assertIn("412", line)
        self.assertIn("503", line)

    def test_a_quote_run_publishes_to_instagram(self):
        d = tempfile.mkdtemp()
        hist = os.path.join(d, "history.json")
        cfg = {"upload_facebook": True, "upload_instagram": True}

        def fake_image(quote, path):
            with open(path, "wb") as f:
                f.write(b"x")

        with mock.patch.object(auto.gen, "_get_quote", lambda *a, **k: "الصبر"), \
             mock.patch.object(auto.gen, "make_image", fake_image), \
             mock.patch.object(auto.brand, "stamp", lambda p: None), \
             mock.patch.object(auto.facebook, "upload_facebook_photo",
                               lambda *a, **k: "photo-1"), \
             mock.patch.object(auto.ig_photo, "publish_photo",
                               lambda *a, **k: ("ig-1", "")):
            rc = auto.main(cfg=cfg, now=1.0, hist_path=hist, work_dir=d,
                           lock_path=os.path.join(d, "lock"))
        self.assertEqual(rc, 0)
        with open(hist, encoding="utf-8") as f:
            rec = json.load(f)[-1]
        self.assertEqual(rec["fb"], "ok")
        self.assertEqual(rec["ig"], "ok")


if __name__ == "__main__":
    unittest.main()
