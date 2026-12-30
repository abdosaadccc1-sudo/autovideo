#!/usr/bin/env python3
"""Pollinations: صورة من غير مفتاح، وفشل مقفول، ومفيش ملف نصف مكتوب.

القواعد اللي بنختبرها: رد مش 200 = False، رد مش صورة = False، صورة أصغر من
الحد = False، والحد (402) بيتقال بالثواني من غير انتظار ولا إعادة محاولة.
"""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.script import pollinations

IMAGE = b"\xff\xd8\xff\xe0" + b"x" * 4096


def quiet(*a, **k):
    pass


class FakeHttp:
    class _Response:
        def __init__(self, code, headers, content):
            self.status_code = code
            self.headers = headers
            self.content = content

    def __init__(self, code=200, headers=None, content=IMAGE, boom=None):
        self.code = code
        self.headers = {"content-type": "image/jpeg"} if headers is None else headers
        self.content = content
        self.boom = boom
        self.calls = []
        self.headers_sent = None

    def get(self, url, headers=None, timeout=None, **k):
        self.calls.append(url)
        self.headers_sent = headers or {}
        if self.boom:
            raise self.boom
        return self._Response(self.code, self.headers, self.content)


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.dir.name, "img.jpg")

    def tearDown(self):
        self.dir.cleanup()

    def test_an_image_is_written(self):
        http = FakeHttp()
        ok = pollinations.generate("mosque at night", self.out, http=http, log=quiet)
        self.assertTrue(ok)
        with open(self.out, "rb") as fh:
            self.assertEqual(fh.read(), IMAGE)
        self.assertFalse(os.path.exists(self.out + ".part"))

    def test_the_url_carries_the_prompt_and_the_size(self):
        http = FakeHttp()
        pollinations.generate("mosque night", self.out, width=720, height=1280,
                              seed=7, http=http, log=quiet)
        url = http.calls[0]
        self.assertIn("mosque%20night", url)
        self.assertIn("width=720", url)
        self.assertIn("height=1280", url)
        self.assertIn("seed=7", url)
        self.assertIn("nologo=true", url)

    def test_an_empty_prompt_never_calls_the_network(self):
        http = FakeHttp()
        self.assertFalse(pollinations.generate("   ", self.out, http=http, log=quiet))
        self.assertEqual(http.calls, [])

    def test_the_rate_limit_is_reported_not_waited(self):
        lines = []
        http = FakeHttp(code=402, headers={"retry-after": "45"})
        ok = pollinations.generate("x", self.out, http=http, log=lines.append)
        self.assertFalse(ok)
        self.assertEqual(len(http.calls), 1)
        self.assertEqual(len(lines), 1)
        self.assertIn("45", lines[0])
        self.assertFalse(os.path.exists(self.out))

    def test_a_non_200_is_a_no(self):
        http = FakeHttp(code=500)
        self.assertFalse(pollinations.generate("x", self.out, http=http, log=quiet))
        self.assertFalse(os.path.exists(self.out))

    def test_an_html_page_is_not_an_image(self):
        http = FakeHttp(headers={"content-type": "text/html; charset=utf-8"},
                        content=b"<html>" + b"x" * 4096)
        self.assertFalse(pollinations.generate("x", self.out, http=http, log=quiet))
        self.assertFalse(os.path.exists(self.out))

    def test_a_tiny_body_is_not_an_image(self):
        http = FakeHttp(content=b"\xff\xd8")
        self.assertFalse(pollinations.generate("x", self.out, http=http, log=quiet))
        self.assertFalse(os.path.exists(self.out))

    def test_a_network_error_is_a_no_not_an_exception(self):
        http = FakeHttp(boom=RuntimeError("boom"))
        self.assertFalse(pollinations.generate("x", self.out, http=http, log=quiet))

    def test_the_token_is_sent_only_when_it_exists(self):
        http = FakeHttp()
        pollinations.generate("x", self.out, http=http, log=quiet)
        self.assertEqual(http.headers_sent, {})
        old = os.environ.get("POLLINATIONS_TOKEN")
        os.environ["POLLINATIONS_TOKEN"] = "t-123"
        try:
            http2 = FakeHttp()
            pollinations.generate("x", self.out, http=http2, log=quiet)
            self.assertEqual(http2.headers_sent.get("Authorization"), "Bearer t-123")
        finally:
            if old is None:
                os.environ.pop("POLLINATIONS_TOKEN", None)
            else:
                os.environ["POLLINATIONS_TOKEN"] = old

    def test_a_missing_folder_is_created(self):
        deep = os.path.join(self.dir.name, "a", "b", "img.jpg")
        self.assertTrue(pollinations.generate("x", deep, http=FakeHttp(), log=quiet))
        self.assertTrue(os.path.isfile(deep))


if __name__ == "__main__":
    unittest.main()
