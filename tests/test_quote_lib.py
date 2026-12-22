#!/usr/bin/env python3
"""quotes/lib.py: الحكم، الخلفيات، الكابشن، وصورة إنستجرام."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.quotes import lib


class Resp:
    def __init__(self, code=200, payload=None, text=""):
        self.status_code = code
        self.ok = 200 <= code < 300
        self._p = payload or {}
        self.text = text

    def json(self):
        return self._p


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self._orig = (lib.BASE, lib.BG, lib.OUT, lib.QF, lib.SF, lib.SOCF)
        lib.BASE = d
        lib.BG = os.path.join(d, "quote_bgs")
        lib.OUT = os.path.join(d, "quote_out")
        lib.QF = os.path.join(d, "quotes.json")
        lib.SF = os.path.join(lib.BG, "styles.json")
        lib.SOCF = os.path.join(d, "quote_social.json")
        os.makedirs(lib.BG, exist_ok=True)

    def tearDown(self):
        (lib.BASE, lib.BG, lib.OUT, lib.QF, lib.SF, lib.SOCF) = self._orig
        self.tmp.cleanup()


class TextTests(Base):
    def test_clean_text_strips_invisible_and_extra_spaces(self):
        self.assertEqual(lib.clean_text("  حكمة\u200f   جميلة \n\n سطر "), "حكمة جميلة\n\nسطر")

    def test_list_quotes_keeps_only_non_empty_strings(self):
        Path(lib.QF).write_text(json.dumps(["حكمة", "", 5, "  ", "أخرى"], ensure_ascii=False),
                                encoding="utf-8")
        self.assertEqual(lib.list_quotes(), ["حكمة", "أخرى"])

    def test_pick_quote_prefers_the_list(self):
        Path(lib.QF).write_text(json.dumps(["وحيدة"], ensure_ascii=False), encoding="utf-8")
        self.assertEqual(lib.pick_quote({}), ("وحيدة", "list"))

    def test_pick_quote_falls_back_to_builtin(self):
        with mock.patch.object(lib, "_gemini_quote", lambda cfg=None, http=None: None):
            text, src = lib.pick_quote({})
        self.assertEqual(src, "builtin")
        self.assertIn(text, lib.BUILTIN)

    def test_pick_quote_uses_gemini_when_available(self):
        with mock.patch.object(lib, "_gemini_quote", lambda cfg=None, http=None: "حكمة من جيميني"):
            self.assertEqual(lib.pick_quote({}), ("حكمة من جيميني", "gemini"))

    def test_gemini_needs_a_real_key(self):
        self.assertIsNone(lib._gemini_quote({"gemini_key": "short"}))


class BgTests(Base):
    def test_pick_bg_skips_plain(self):
        Path(os.path.join(lib.BG, "plain_01.png")).write_bytes(b"x")
        self.assertIsNone(lib.pick_bg())
        Path(os.path.join(lib.BG, "photo_1.jpg")).write_bytes(b"x")
        self.assertEqual(lib.pick_bg(), "photo_1.jpg")

    def test_auto_pick_reports_style(self):
        Path(os.path.join(lib.BG, "photo_1.jpg")).write_bytes(b"x")
        Path(lib.QF).write_text(json.dumps(["حكمة"]), encoding="utf-8")
        lib._wj(lib.SF, {"photo_1.jpg": {"size": 70}})
        a = lib.auto_pick({})
        self.assertEqual(a["text"], "حكمة")
        self.assertEqual(a["style"], {"size": 70})
        self.assertEqual(a["source"], "list")

    def test_gen_bgs_is_disabled(self):
        self.assertEqual(lib.gen_bgs(), 0)

    def test_png_writer_makes_a_real_png(self):
        p = os.path.join(self.tmp.name, "p.png")
        lib._png(p, 8, 8, "112233", "445566")
        self.assertEqual(Path(p).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


class CaptionTests(Base):
    def test_handle_forms(self):
        self.assertEqual(lib._handle("https://www.tiktok.com/@ahmeedsaad25"), "@ahmeedsaad25")
        self.assertEqual(lib._handle("https://www.instagram.com/lfth5538"), "@lfth5538")

    def test_caption_has_name_and_tags(self):
        cap = lib.build_caption("  من جدّ وجد  ")
        self.assertIn("✨ من جدّ وجد", cap)
        self.assertIn("تيك توك: @ahmeedsaad25", cap)
        self.assertIn("#حكمة", cap)

    def test_links_block_only_when_asked(self):
        self.assertNotIn("🔗 الروابط", lib.build_caption("حكمة"))
        self.assertIn("🔗 الروابط", lib.build_caption("حكمة", links=True))

    def test_social_file_is_created_with_defaults(self):
        lib.build_caption("حكمة")
        self.assertTrue(os.path.exists(lib.SOCF))


class IgPhotoTests(Base):
    def _file(self):
        p = os.path.join(self.tmp.name, "q.jpg")
        Path(p).write_bytes(b"jpg")
        return p

    def test_missing_credentials(self):
        ok, msg = lib.ig_photo(self._file(), "cap", cfg={})
        self.assertFalse(ok)
        self.assertIn("ig_user_id", msg)

    def test_publishes_through_facebook_hosted_image(self):
        class H:
            def __init__(self):
                self.posts = []
            def post(self, url, **kw):
                self.posts.append(url)
                if url.endswith("/photos"):
                    return Resp(200, {"id": "ph1"})
                if url.endswith("/media"):
                    return Resp(200, {"id": "c1"})
                if url.endswith("/media_publish"):
                    return Resp(200, {"id": "m1"})
                return Resp(500, text="no")
            def get(self, url, **kw):
                if url.endswith("/ph1"):
                    return Resp(200, {"images": [{"source": "https://x/i.jpg"}]})
                return Resp(200, {"status_code": "FINISHED"})

        h = H()
        ok, res = lib.ig_photo(self._file(), "cap",
                               cfg={"ig_user_id": "u", "fb_page_token": "t",
                                    "fb_page_id": "p"},
                               http=h, sleep_fn=lambda s: None)
        self.assertTrue(ok)
        self.assertEqual(res, "m1")
        self.assertIn("v20.0", h.posts[0])

    def test_host_failure_is_reported(self):
        class H:
            def post(self, url, **kw):
                return Resp(500, text="nope")
            def get(self, url, **kw):
                return Resp(500, text="nope")

        ok, msg = lib.ig_photo(self._file(), "cap",
                               cfg={"ig_user_id": "u", "page_token": "t"},
                               http=H(), sleep_fn=lambda s: None)
        self.assertFalse(ok)
        self.assertIn("استضافة", msg)


class HandlerTests(Base):
    class H:
        def __init__(self, path, body=None):
            self.path = path
            self.body = body
            self.sent = None
            self.code = None
        def send_json(self, obj, code=200):
            self.sent, self.code = obj, code
            return obj
        def send_bytes(self, data, ctype):
            self.sent = data
            return data
        def read_body(self):
            return self.body

    def test_list_route(self):
        h = self.H("/api/qb/list")
        self.assertIn("bgs", lib.handle(h, "GET"))

    def test_img_route_rejects_bad_name(self):
        h = self.H("/api/qb/img?n=../../etc/passwd")
        lib.handle(h, "GET")
        self.assertEqual(h.code, 404)

    def test_quote_add_then_del(self):
        h = self.H("/api/qb/quote_add", {"t": "حكمة أولى\n\nحكمة تانية"})
        self.assertEqual(lib.handle(h, "POST")["n"], 2)
        self.assertEqual(len(lib.list_quotes()), 2)
        h2 = self.H("/api/qb/quote_del", {"i": 0})
        lib.handle(h2, "POST")
        self.assertEqual(lib.list_quotes(), ["حكمة تانية"])

    def test_unknown_route(self):
        h = self.H("/api/qb/nope")
        lib.handle(h, "GET")
        self.assertEqual(h.code, 404)

    def test_publish_saves_the_image(self):
        import base64
        data = "data:image/jpeg;base64," + base64.b64encode(b"jpegdata").decode()
        h = self.H("/api/qb/publish", {"img": data, "text": "حكمة"})
        res = lib.handle(h, "POST")
        self.assertTrue(os.path.exists(res["res"]["saved"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
