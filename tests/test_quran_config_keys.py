#!/usr/bin/env python3
"""مفاتيح إعدادات القرآن: نفس أسماء المشروع، والغياب بيبان مش بيتحوّل لاختيار عشوائي.

الحالة اللي بيمنعها: quran كان بيقرا cfg["gemini_key"] مباشرة، والـKeyError
كان بيتخفي تحت "Gemini مردش، اختيار عشوائي"، وفشل الخلفيات كان بيقول
"راجع مفتاح Pixabay" حتى لما المفتاح موجود.
"""
import io
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import config
from autovideo.quran import bg, pick


class Resp:
    def __init__(self, payload=None, ok=True, content=b""):
        self._p = payload or {}
        self.ok = ok
        self.content = content

    def json(self):
        return self._p


HITS = {"video": [{"id": 1, "tags": "mountain nature", "pageURL": "https://p/1",
                   "user": "u", "videos": {"medium": {"url": "https://v/1.mp4",
                                                      "width": 1920, "height": 1080,
                                                      "thumbnail": "https://t/1.jpg"}}}],
        "photo": []}


class FakeHttp:
    def __init__(self, hits=None):
        self.hits = hits if hits is not None else HITS
        self.urls = []

    def get(self, url, **kw):
        self.urls.append(url)
        if "api/videos" in url:
            return Resp({"hits": self.hits["video"]})
        if "pixabay.com/api/" in url:
            return Resp({"hits": self.hits["photo"]})
        return Resp(ok=True, content=b"x" * 20000)


class KeyAccessorTests(unittest.TestCase):
    def test_the_accessors_accept_the_names_the_project_uses(self):
        self.assertEqual(config.gemini_key({"gemini_key": "k1"}), "k1")
        self.assertEqual(config.gemini_key({"gemini_api_key": "k2"}), "k2")
        self.assertEqual(config.pixabay_key({"pixabay_key": "p1"}), "p1")
        self.assertEqual(config.pixabay_key({"pixabay_api_key": "p2"}), "p2")
        self.assertEqual(config.gemini_key({}), "")

    def test_the_model_default_is_the_project_default(self):
        self.assertEqual(config.gemini_model({}), "gemini-3.6-flash")
        self.assertEqual(config.gemini_model({"gemini_model": "m"}), "m")


class BackgroundKeyTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = self.tmp.name
        self.used = self.tmp.name + "/used.json"

    def test_the_background_search_uses_the_project_key(self):
        http = FakeHttp()
        out = bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used,
                      http=http, vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertEqual(len(out), 1)
        self.assertTrue(any("pixabay" in u for u in http.urls))

    def test_the_alias_key_works_too(self):
        http = FakeHttp()
        out = bg.pick({"pixabay_api_key": "k"}, 1, self.work, used_path=self.used,
                      http=http, vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertEqual(len(out), 1)

    def test_a_missing_key_names_the_key(self):
        with self.assertRaises(SystemExit) as ctx:
            bg.pick({}, 1, self.work, used_path=self.used, http=FakeHttp(),
                    vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertIn("pixabay_key", str(ctx.exception))

    def test_nothing_found_says_what_came_back(self):
        http = FakeHttp(hits={"video": [], "photo": []})
        with self.assertRaises(SystemExit) as ctx:
            bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used,
                    http=http, vision_fn=lambda c, t: True, log=lambda m: None)
        msg = str(ctx.exception)
        self.assertIn("جربت", msg)
        self.assertIn("0 نتيجة", msg)


class GeminiChooseTests(unittest.TestCase):
    def test_a_missing_key_raises_with_the_key_name(self):
        with self.assertRaises(RuntimeError) as ctx:
            pick.ai_choose([(1, 1)], cfg={}, log=lambda m: None)
        self.assertIn("gemini_key", str(ctx.exception))

    def test_a_gemini_failure_logs_the_exception_not_a_bare_keyerror(self):
        logs = []

        class BadHttp:
            def post(self, *a, **k):
                raise ValueError("HTTP 500 from Gemini")

        out = pick.ai_choose([(1, 1)], cfg={"gemini_key": "k"}, http=BadHttp(),
                             opener=lambda req: io.BytesIO('{"data": {"text": "اية"}}'.encode("utf-8")),
                             log=logs.append)
        self.assertEqual(out, (1, 1))
        self.assertIn("ValueError", "\n".join(logs))
        self.assertIn("HTTP 500 from Gemini", "\n".join(logs))

    def test_a_missing_field_in_the_response_names_the_key(self):
        logs = []

        class EmptyHttp:
            def post(self, *a, **k):
                return Resp({"candidates": []})

        pick.ai_choose([(1, 1)], cfg={"gemini_key": "k"}, http=EmptyHttp(),
                       opener=lambda req: io.BytesIO('{"data": {"text": "اية"}}'.encode("utf-8")),
                       log=logs.append)
        text = "\n".join(logs)
        self.assertIn("مردش", text)
        self.assertTrue("IndexError" in text or "KeyError" in text, text)


if __name__ == "__main__":
    unittest.main()
