"""مسار الكاروسيل: شرائح محلية + ألبوم فيسبوك، ومفيش نشر في dry-run.

السلوت 15:00 كان `null` لأن carousel/build.py بيرسم بس ومفيش pipeline ولا ناشر
متعدد الصور. الاختبارات دي بتثبت: الـpipeline بيبني الشرائح، والألبوم بيترفع
بالطريقة الرسمية (صور unpublished + بوست attached_media)، وإنستجرام TODO معلن.
"""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from autovideo.carousel import auto as carousel_auto
from autovideo.carousel import publish as carousel_publish


class Resp:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.ok = status_code < 400

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, photo_resp=None, feed_resp=None):
        self.photo_resp = photo_resp or Resp(200, {"id": "p1"})
        self.feed_resp = feed_resp or Resp(200, {"id": "post1"})
        self.posts = []

    def post(self, url, data=None, files=None, timeout=None):
        self.posts.append((url, data, files))
        if url.endswith("/photos"):
            return Resp(self.photo_resp.status_code,
                        {"id": "p%d" % len(self.posts)} if self.photo_resp.status_code < 400
                        else self.photo_resp.json())
        return self.feed_resp


def _slides(directory, n=3):
    paths = []
    for i in range(n):
        p = os.path.join(directory, "slide_%02d.jpg" % (i + 1))
        with open(p, "wb") as fh:
            fh.write(b"\xff\xd8fakejpeg")
        paths.append(p)
    return paths


CFG = {"fb_page_id": "PAGE1", "fb_page_token": "TOK"}


class FacebookAlbumTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.paths = _slides(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_dry_run_posts_nothing(self):
        http = FakeHttp()
        rep = carousel_publish.facebook_album({"title": "حكمة"}, self.paths, cfg=CFG,
                                              http=http, log=lambda *a: None)
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["dry_run"])
        self.assertEqual(http.posts, [])

    def test_album_uploads_unpublished_then_one_post(self):
        http = FakeHttp()
        rep = carousel_publish.facebook_album({"title": "حكمة"}, self.paths, cfg=CFG,
                                              http=http, dry_run=False, log=lambda *a: None)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["post_id"], "post1")
        self.assertEqual(len(rep["photo_ids"]), 3)
        photo_calls = [p for p in http.posts if p[0].endswith("/photos")]
        self.assertEqual(len(photo_calls), 3)
        self.assertEqual(photo_calls[0][1]["published"], "false")
        feed = http.posts[-1]
        self.assertTrue(feed[0].endswith("/feed"))
        self.assertIn("attached_media[0]", feed[1])
        self.assertIn('"media_fbid"', feed[1]["attached_media[0]"])

    def test_one_photo_is_refused(self):
        rep = carousel_publish.facebook_album({"title": "x"}, self.paths[:1], cfg=CFG,
                                              http=FakeHttp(), dry_run=False,
                                              log=lambda *a: None)
        self.assertFalse(rep["ok"])
        self.assertIn("صورتين", rep["error"])

    def test_graph_error_is_recorded_in_full(self):
        body = {"error": {"code": 190, "type": "OAuthException",
                          "message": "Invalid token", "error_subcode": 460}}
        http = FakeHttp(photo_resp=Resp(400, body))
        rep = carousel_publish.facebook_album({"title": "x"}, self.paths, cfg=CFG,
                                              http=http, dry_run=False, log=lambda *a: None)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["error"]["code"], 190)
        self.assertEqual(rep["error"]["subcode"], 460)
        self.assertEqual(rep["error"]["message"], "Invalid token")

    def test_missing_page_token_is_named(self):
        rep = carousel_publish.facebook_album({"title": "x"}, self.paths, cfg={},
                                              http=FakeHttp(), dry_run=False,
                                              log=lambda *a: None)
        self.assertFalse(rep["ok"])
        self.assertIn("fb_page", rep["error"])

    def test_instagram_is_an_explicit_todo(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = carousel_publish.instagram_carousel({"title": "x"}, self.paths,
                                                      cfg=CFG, log=print)
        self.assertFalse(rep["ok"])
        self.assertIn("instagram", rep["todo"])
        self.assertIn("TODO", out.getvalue())


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _render(self, text, out=None, **kw):
        with open(out, "wb") as fh:
            fh.write(b"\xff\xd8x")
        return out

    def test_run_builds_slides_and_skips_publish_on_dry_run(self):
        http = FakeHttp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = carousel_auto.run(dry_run=True, slides=3, lines=["أ", "ب", "ج"],
                                    work=self.dir, cfg=CFG, render=self._render,
                                    http=http, log=print)
        self.assertEqual(len(res["slides"]), 3)
        self.assertTrue(res["publish"]["dry_run"])
        self.assertEqual(http.posts, [])
        self.assertEqual(len(json.load(open(os.path.join(self.dir, "carousel",
                                                         "manifest.json"),
                                            encoding="utf-8"))["slides"]), 3)

    def test_run_publishes_when_not_dry(self):
        http = FakeHttp()
        res = carousel_auto.run(dry_run=False, slides=2, lines=["أ", "ب"],
                                work=self.dir, cfg=CFG, render=self._render,
                                http=http, log=lambda *a: None)
        self.assertTrue(res["publish"]["ok"])
        self.assertEqual(res["publish"]["post_id"], "post1")

    def test_cli_returns_zero_on_success(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = carousel_auto.main(["--dry-run", "--slides", "2", "--line", "أ",
                                     "--line", "ب", "--work", self.dir])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
