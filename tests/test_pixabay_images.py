#!/usr/bin/env python3
"""Pixabay صور: نفس مفتاح المشروع، فشل مقفول، ومن غير طباعة المفتاح."""
import unittest

import helpers  # noqa: F401

from autovideo.script import pixabay_images

HIT = {
    "id": 1234567,
    "pageURL": "https://pixabay.com/photos/mosque-1234567/",
    "tags": "mosque, night, islam",
    "previewURL": "https://cdn.pixabay.com/preview/mosque.jpg",
    "webformatURL": "https://cdn.pixabay.com/web/mosque.jpg",
    "largeImageURL": "https://cdn.pixabay.com/large/mosque.jpg",
    "imageWidth": 1920,
    "imageHeight": 1080,
    "user": "someone",
}


def quiet(*a, **k):
    pass


class FakeHttp:
    def __init__(self, payload=None, code=200, boom=None, raw=None):
        self.payload = payload
        self.code = code
        self.boom = boom
        self.raw = raw
        self.calls = 0
        self.params = None

    class _Response:
        def __init__(self, code, payload, raw):
            self.status_code = code
            self._payload = payload
            self._raw = raw

        def json(self):
            if self._raw is not None:
                raise ValueError(self._raw)
            return self._payload

    def get(self, url, params=None, timeout=None, **k):
        self.calls += 1
        self.params = params
        if self.boom:
            raise self.boom
        return self._Response(self.code, self.payload, self.raw)


class SearchTests(unittest.TestCase):
    def test_a_hit_comes_back_normalized(self):
        http = FakeHttp({"hits": [HIT]})
        results = pixabay_images.search("mosque", http=http, log=quiet, key="k")
        self.assertEqual(len(results), 1)
        item = results[0]
        self.assertEqual(item["id"], "1234567")
        self.assertEqual(item["url"], HIT["largeImageURL"])
        self.assertEqual(item["thumbnail"], HIT["previewURL"])
        self.assertEqual(item["width"], 1920)
        self.assertEqual(item["license"], pixabay_images.LICENSE)

    def test_the_params_carry_the_query_and_the_key(self):
        http = FakeHttp({"hits": [HIT]})
        pixabay_images.search("mosque night", count=5, http=http, log=quiet, key="k")
        self.assertEqual(http.params["q"], "mosque night")
        self.assertEqual(http.params["key"], "k")
        self.assertEqual(http.params["image_type"], "photo")
        self.assertEqual(http.params["safesearch"], "true")

    def test_per_page_stays_inside_the_api_limits(self):
        http = FakeHttp({"hits": [HIT]})
        pixabay_images.search("mosque", count=1, http=http, log=quiet, key="k")
        self.assertEqual(http.params["per_page"], 3, "الحد الأدنى في الـAPI ٣")
        pixabay_images.search("mosque", count=9999, http=http, log=quiet, key="k")
        self.assertEqual(http.params["per_page"], 200)

    def test_an_orientation_filter_is_passed_through(self):
        http = FakeHttp({"hits": [HIT]})
        pixabay_images.search("mosque", orientation="Vertical", http=http,
                              log=quiet, key="k")
        self.assertEqual(http.params["orientation"], "vertical")

    # ---------- الفشل المقفول ----------

    def test_no_key_means_no_call(self):
        http = FakeHttp({"hits": [HIT]})
        self.assertEqual(pixabay_images.search("mosque", http=http, log=quiet, key=""),
                         [])
        self.assertEqual(http.calls, 0)

    def test_an_empty_query_does_not_call_the_api(self):
        http = FakeHttp({"hits": [HIT]})
        self.assertEqual(pixabay_images.search("  ", http=http, log=quiet, key="k"), [])
        self.assertEqual(http.calls, 0)

    def test_a_hit_without_an_image_url_is_dropped(self):
        bad = dict(HIT)
        bad.pop("largeImageURL")
        http = FakeHttp({"hits": [bad, HIT]})
        self.assertEqual(len(pixabay_images.search("mosque", http=http, log=quiet,
                                                   key="k")), 1)

    def test_a_network_error_is_an_empty_list(self):
        http = FakeHttp(boom=RuntimeError("dns"))
        self.assertEqual(pixabay_images.search("mosque", http=http, log=quiet,
                                               key="k"), [])

    def test_a_401_is_an_empty_list(self):
        http = FakeHttp({"hits": [HIT]}, code=401)
        self.assertEqual(pixabay_images.search("mosque", http=http, log=quiet,
                                               key="k"), [])

    def test_broken_json_is_an_empty_list(self):
        http = FakeHttp(raw="nope")
        self.assertEqual(pixabay_images.search("mosque", http=http, log=quiet,
                                               key="k"), [])

    def test_a_payload_without_hits_is_an_empty_list(self):
        http = FakeHttp({"total": 0})
        self.assertEqual(pixabay_images.search("mosque", http=http, log=quiet,
                                               key="k"), [])

    def test_the_key_never_shows_up_in_the_log(self):
        lines = []
        http = FakeHttp({"hits": []})
        pixabay_images.search("mosque", http=http, log=lines.append, key="SECRETKEY")
        self.assertFalse(any("SECRETKEY" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
