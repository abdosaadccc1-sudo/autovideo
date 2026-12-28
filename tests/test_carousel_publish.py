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
from unittest import mock

from autovideo.carousel import auto as carousel_auto
from autovideo import history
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

    def test_instagram_needs_a_public_url_per_slide(self):
        """إنستجرام بيسحب من URL مش من ملف: من غير روابط مفيش نشر."""
        rep = carousel_publish.instagram_carousel({"title": "x"}, self.paths,
                                                  cfg=CFG, log=print)
        self.assertFalse(rep["ok"])
        self.assertIn("URL", rep["error"])
        self.assertIsNone(rep["media_id"])


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _render(self, text, out=None, bg=None, role="body", **kw):
        with open(out, "wb") as fh:
            fh.write(b"\xff\xd8x")
        return out

    def test_run_builds_cover_bodies_and_cta(self):
        http = FakeHttp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = carousel_auto.run(dry_run=True, slides=3, lines=["أ", "ب", "ج"],
                                    work=self.dir, cfg=CFG, render=self._render,
                                    http=http, log=print, style="cards")
        self.assertEqual(len(res["slides"]), 5)
        self.assertTrue(res["publish"]["dry_run"])
        self.assertEqual(http.posts, [])

    @mock.patch.object(carousel_auto.publish_dupe, "recent_posts",
                        return_value={"ok": True, "posts": []})
    @mock.patch.object(carousel_auto.history, "published_today", return_value=False)
    @mock.patch.object(carousel_auto.history, "add", return_value=True)
    def test_run_publishes_and_records_shared_slot_guard(self, add, published, recent):
        http = FakeHttp()
        res = carousel_auto.run(dry_run=False, slides=2, lines=["أ", "ب"],
                                work=self.dir, cfg=CFG, render=self._render,
                                http=http, log=lambda *a: None, style="cards")
        self.assertTrue(res["publish"]["ok"])
        self.assertEqual(res["publish"]["post_id"], "post1")
        self.assertTrue(res["slot_guard_recorded"])
        saved = add.call_args.args[0]
        self.assertTrue(saved["kind"].startswith("verse@"))
        self.assertEqual(saved["fb_video_id"], "post1")

    @mock.patch.object(carousel_auto.publish_dupe, "recent_posts",
                        return_value={"ok": True, "posts": []})
    @mock.patch.object(carousel_auto.history, "published_today", return_value=False)
    @mock.patch.object(carousel_auto.history, "add", return_value=False)
    def test_run_fails_visibly_when_confirmed_publish_lock_cannot_be_saved(
            self, add, published, recent):
        http = FakeHttp()
        res = carousel_auto.run(dry_run=False, slides=2, lines=["أ", "ب"],
                                work=self.dir, cfg=CFG, render=self._render,
                                http=http, log=lambda *a: None, style="cards")
        self.assertFalse(res["publish"]["ok"])
        self.assertTrue(res["publish"]["published_but_unlocked"])
        self.assertEqual(res["publish"]["post_id"], "post1")
        self.assertIn("slot lock was not persisted", res["publish"]["error"]["message"])
        add.assert_called_once()

    @mock.patch.object(carousel_auto.publish_dupe, "recent_posts",
                        return_value={"ok": True, "posts": []})
    @mock.patch.object(carousel_auto.history, "published_today", return_value=True)
    def test_run_skips_when_legacy_pipeline_already_claimed_the_slot(self, published, recent):
        http = FakeHttp()
        res = carousel_auto.run(dry_run=False, slides=2, lines=["أ", "ب"],
                                work=self.dir, cfg=CFG, render=self._render,
                                http=http, log=lambda *a: None, style="cards")
        self.assertTrue(res["publish"]["skipped"])
        self.assertTrue(res["slot_guard_skipped"].startswith("verse@"))
        self.assertEqual(http.posts, [])

    @mock.patch.object(carousel_auto.publish_dupe, "recent_posts",
                        return_value={"ok": False, "error": "Graph timeout"})
    @mock.patch.object(carousel_auto.history, "published_today", return_value=False)
    def test_run_fails_closed_when_duplicate_check_is_unavailable(self, published, recent):
        http = FakeHttp()
        res = carousel_auto.run(dry_run=False, slides=2, lines=["أ", "ب"],
                                work=self.dir, cfg=CFG, render=self._render,
                                http=http, log=lambda *a: None, style="cards")
        self.assertFalse(res["publish"]["ok"])
        self.assertIn("duplicate check unavailable", res["publish"]["error"]["message"])
        self.assertEqual(http.posts, [])

    def test_cli_returns_zero_on_success(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = carousel_auto.main(["--dry-run", "--slides", "2", "--line", "أ",
                                     "--line", "ب", "--work", self.dir,
                                     "--style", "cards"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()


ALLOW = ["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg", "f.jpg"]


class CardsTests(unittest.TestCase):
    """ستايل الكاروسيل: غلاف + نصوص + CTA، ستايل واحد، وخلفية فريدة لكل شريحة."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.bgs = os.path.join(self.dir, "bgs")
        os.makedirs(self.bgs)
        # أنماط مختلفة فعلًا (ضوضاء ببذرة ثابتة): الصور السادة كلها بتطلع نفس
        # الهاش، فمش هتفرّق في اختبار التفرّد.
        import random
        from PIL import Image
        for i, name in enumerate(["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg", "f.jpg"]):
            rnd = random.Random(1000 + i)
            im = Image.new("RGB", (64, 64))
            im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
                        for _ in range(64 * 64)])
            im.save(os.path.join(self.bgs, name))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cover_and_cta_are_included(self):
        calls = []

        def fake_render(text, out, bg, role="body"):
            calls.append((role, text, os.path.basename(bg)))
            with open(out, "wb") as fh:
                fh.write(b"x")
            return out

        out = carousel_auto.build_cards(["أ", "ب", "ج"], self.dir, bg_dir=self.bgs,
                                        render_fn=fake_render, log=lambda *a: None,
                                        allow=ALLOW)
        roles = [c[0] for c in calls]
        self.assertEqual(roles[0], "cover")
        self.assertEqual(roles[-1], "cta")
        self.assertEqual(roles.count("body"), 3)
        self.assertEqual(len(out), 5)

    def test_cover_shows_account_not_first_quote(self):
        calls = []

        def fake_render(text, out, bg, role="body"):
            calls.append((role, text))
            with open(out, "wb") as fh:
                fh.write(b"x")
            return out

        carousel_auto.build_cards(["أ", "ب", "ج"], self.dir, bg_dir=self.bgs,
                                  render_fn=fake_render, log=lambda *a: None,
                                  allow=ALLOW)
        self.assertEqual(calls[0][0], "cover")
        self.assertEqual(calls[0][1], "", "الغلاف مابيعرضش حكمة")
        bodies = [t for role, t in calls if role == "body"]
        self.assertEqual(bodies, ["أ", "ب", "ج"], "الحكم تبدأ من شريحة ٢")

    def test_backgrounds_are_unique(self):
        used = []

        def fake_render(text, out, bg, role="body"):
            used.append(bg)
            with open(out, "wb") as fh:
                fh.write(b"x")
            return out

        carousel_auto.build_cards(["أ", "ب", "ج"], self.dir, bg_dir=self.bgs,
                                  render_fn=fake_render, log=lambda *a: None,
                                  allow=ALLOW)
        self.assertEqual(len(used), len(set(used)), "نفس الخلفية اتستخدمت مرتين")

    def test_scarce_backgrounds_trim_texts_instead_of_repeating(self):
        # ٣ خلفيات فريدة بس والمطلوب ٧: نقلل النصوص بدل ما نكرر خلفية.
        few = os.path.join(self.dir, "few")
        os.makedirs(few)
        for name in ["a.jpg", "b.jpg", "c.jpg"]:
            shutil.copy(os.path.join(self.bgs, name), os.path.join(few, name))
        used = []

        def fake_render(text, out, bg, role="body"):
            used.append(bg)
            with open(out, "wb") as fh:
                fh.write(b"x")
            return out

        out = carousel_auto.build_cards(["أ", "ب", "ج", "د", "ه"], self.dir,
                                        bg_dir=few, render_fn=fake_render,
                                        log=lambda *a: None, allow=ALLOW)
        self.assertEqual(len(out), 3, "لازم غلاف + نص + CTA")
        self.assertEqual(len(used), len(set(used)), "خلفية اتكررت")

    def test_rejected_backgrounds_are_never_used(self):
        from autovideo.carousel import backgrounds as bgs_mod
        self.assertIn("photo_494950.jpg", bgs_mod.REJECTED)
        self.assertIn("مترو", bgs_mod.REJECTED["photo_494950.jpg"])
        self.assertNotIn("photo_494950.jpg", bgs_mod.APPROVED)

    def test_similar_backgrounds_are_filtered_by_hash(self):
        from autovideo.carousel import backgrounds as bgs_mod
        from PIL import Image
        src = os.path.join(self.bgs, "a.jpg")
        dup = os.path.join(self.bgs, "a_copy.jpg")
        Image.open(src).save(dup)
        picked, _ = bgs_mod.pick_unique(6, self.bgs, allow=ALLOW + ["a_copy.jpg"])
        names = [os.path.basename(p) for p in picked]
        self.assertFalse("a.jpg" in names and "a_copy.jpg" in names,
                         "خلفيتين شبه متطابقتين اتاخدوا مع بعض")


class DuplicateGuardTests(unittest.TestCase):
    """مفيش بوست كاروسيل مكرر في نفس اليوم."""

    POST = {"id": "123_456", "created_time": "2026-12-27T09:00:00+0000",
            "permalink_url": "https://www.facebook.com/123_456",
            "attachments": {"data": [{"type": "album",
                                      "subattachments": {"data": [{}, {}, {}, {}]}}]}}

    def test_carousel_post_is_recognised(self):
        self.assertTrue(carousel_publish.is_carousel_post(self.POST))
        self.assertFalse(carousel_publish.is_carousel_post(
            {"attachments": {"data": [{"type": "photo"}]}}))

    def test_today_carousel_is_found(self):
        import datetime
        day = datetime.date(2026, 12, 27)
        self.assertIsNotNone(carousel_publish.find_today_carousel([self.POST], today=day))
        self.assertIsNone(carousel_publish.find_today_carousel(
            [self.POST], today=datetime.date(2026, 12, 26)))

    def test_old_carousel_does_not_block_today(self):
        import datetime
        old = dict(self.POST, created_time="2026-12-26T09:00:00+0000")
        self.assertIsNone(carousel_publish.find_today_carousel(
            [old], today=datetime.date(2026, 12, 27)))

    def test_recent_posts_reads_the_page_feed(self):
        class H:
            def get(self, url, params=None, timeout=None):
                self.url, self.params = url, params or {}
                return type("R", (), {"status_code": 200,
                                      "json": lambda s: {"data": [DuplicateGuardTests.POST]}})()
        h = H()
        rep = carousel_publish.recent_posts(cfg=CFG, http=h, log=lambda *_: None)
        self.assertTrue(rep["ok"], rep["error"])
        self.assertEqual(rep["posts"][0]["id"], "123_456")
        self.assertEqual(h.params["access_token"], CFG["fb_page_token"])
