"""إنستجرام الحكمة: رابط من فرع الشرائح، ونشر فعلي بدل التخطي الثابت.

قبل ٣٠ ديسمبر كان `quotes/auto.py` بيحط `PHOTO_HOST_UNAVAILABLE` كتخطية
ثابتة، بحجة إن كل الاستضافات المجانية بترفض السيرفر. الحجة بقت قديمة بعد ما
بقى فيه فرع شرائح في نفس الريبو بيرجّع روابط raw عامة (نفس مسار الكاروسيل).
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from autovideo.publish import ig_photo
from autovideo.quotes import auto


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class _Http:
    def __init__(self, created=None, published=None, status="FINISHED"):
        self.created = created or _Resp(200, {"id": "container-1"})
        self.published = published or _Resp(200, {"id": "media-9"})
        self.status = status
        self.calls = []
        self.gets = []

    def post(self, url, data=None, timeout=None, **kw):
        self.calls.append((url, data or {}))
        if url.endswith("/media"):
            return self.created
        return self.published

    def get(self, url, params=None, timeout=None, **kw):
        self.gets.append((url, params or {}))
        return _Resp(200, {"status_code": self.status, "status": "container " + self.status})


class PublishPhotoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.log_path = os.path.join(self.dir, "upload_errors.jsonl")
        os.environ["AV_UPLOAD_LOG"] = self.log_path
        from autovideo import upload_log
        self._old = upload_log.UPLOAD_LOG
        upload_log.UPLOAD_LOG = self.log_path
        self.cfg = {"ig_user_id": "178", "fb_page_token": "tok"}

    def tearDown(self):
        from autovideo import upload_log
        upload_log.UPLOAD_LOG = self._old

    def _errors(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def test_publishes_with_a_repo_host_url(self):
        http = _Http()
        host_calls = []

        def fake_host(paths, **kw):
            host_calls.append(kw)
            return ["https://raw.example/q.jpg"], {"ok": True}

        with mock.patch.object(ig_photo.instagram, "resolve_ig_user_id",
                               lambda cfg=None, http=None, log=None: ("178", "")), \
             mock.patch.object(ig_photo.config, "page_token",
                               lambda cfg=None: "tok"):
            media_id, reason = ig_photo.publish_photo(
                {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg,
                http=http, log=lambda *_: None, host=fake_host, poll_seconds=0)
        self.assertEqual(media_id, "media-9")
        self.assertEqual(reason, "")
        self.assertEqual(host_calls[0].get("subdir"), "quotes")
        media_calls = [c for c in http.calls if c[0].endswith("/media")]
        self.assertEqual(media_calls[0][1]["image_url"], "https://raw.example/q.jpg")

    def test_no_public_url_is_an_explicit_error(self):
        http = _Http()
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: ([], {"error": "push rejected"}),
            poll_seconds=0)
        self.assertIsNone(media_id)
        self.assertIn("no_public_url", reason)
        errs = self._errors()
        self.assertEqual(errs[-1]["reason"], "no_public_url")

    def test_container_without_an_id_is_an_explicit_error(self):
        http = _Http(created=_Resp(200, {}))
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: (["https://raw.example/q.jpg"], {}),
            poll_seconds=0)
        self.assertIsNone(media_id)
        self.assertEqual(reason, "no_media_id")
        self.assertEqual(self._errors()[-1]["reason"], "no_media_id")

    def test_publish_refused_is_recorded(self):
        http = _Http(published=_Resp(400, {"error": "not ready"}, text="not ready"))
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: (["https://raw.example/q.jpg"], {}),
            poll_seconds=0)
        self.assertIsNone(media_id)
        self.assertIn("publish_failed", reason)
        self.assertTrue(self._errors()[-1]["reason"].startswith("publish_failed"))

    def test_the_container_is_waited_for_before_publishing(self):
        http = _Http()
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: (["https://raw.example/q.jpg"], {}),
            poll_seconds=0)
        self.assertEqual(media_id, "media-9")
        self.assertTrue(http.gets, "لازم يستعلم حالة الحاوية قبل النشر")
        self.assertIn("status_code", http.gets[0][1].get("fields", ""))

    def test_a_failed_container_is_an_explicit_error(self):
        http = _Http(status="ERROR")
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: (["https://raw.example/q.jpg"], {}),
            poll_seconds=0)
        self.assertIsNone(media_id)
        self.assertIn("container_error", reason)
        self.assertEqual(self._errors()[-1]["reason"], "container_error")
        self.assertFalse([c for c in http.calls if c[0].endswith("/media_publish")])

    def test_the_graph_error_text_is_kept(self):
        http = _Http(published=_Resp(400, {"error": {"message": "Media not found"}},
                                     text='{"error":{"message":"Media not found"}}'))
        media_id, reason = ig_photo.publish_photo(
            {"quote_text": "الصبر"}, "/tmp/x.jpg", cfg=self.cfg, http=http,
            log=lambda *_: None,
            host=lambda paths, **kw: (["https://raw.example/q.jpg"], {}),
            poll_seconds=0)
        self.assertIsNone(media_id)
        self.assertIn("Media not found", reason)


class QuotesRunTests(unittest.TestCase):
    def _run(self, ig_result):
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
                               lambda *a, **k: ig_result), \
             mock.patch.object(auto.notify, "notify", lambda *a, **k: None):
            rc = auto.main(cfg=cfg, now=1.0, hist_path=hist, work_dir=d,
                           lock_path=os.path.join(d, "lock"))
        with open(hist, encoding="utf-8") as fh:
            rec = json.load(fh)[-1]
        return rc, rec

    def test_a_quote_run_publishes_to_instagram(self):
        rc, rec = self._run(("ig-1", ""))
        self.assertEqual(rc, 0)
        self.assertEqual(rec["fb"], "ok")
        self.assertEqual(rec["ig"], "ok")

    def test_an_instagram_failure_turns_the_run_red(self):
        rc, rec = self._run((None, "no_public_url: x"))
        self.assertEqual(rc, 1)
        self.assertIsNone(rec["ig"])


if __name__ == "__main__":
    unittest.main()
