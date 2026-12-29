#!/usr/bin/env python3
"""Openverse: بحث صور بترخيص واضح، من غير مفتاح، وفشل مقفول.

القاعدة: أي نتيجة ناقصة معرّف أو رابط أو ترخيص = مش صالحة = بتتشال.
وأي فشل من الشبكة = [] مش استثناء.
"""
import json
import unittest

import helpers  # noqa: F401

from autovideo.script import openverse

ITEM = {
    "id": "0e5b1d0e-1111-2222-3333-444455556666",
    "title": "Mosque at night",
    "url": "https://upload.wikimedia.org/mosque.jpg",
    "thumbnail": "https://api.openverse.org/v1/images/0e5b/thumbs/mosque.jpg",
    "creator": "Someone",
    "creator_url": "https://example.org/someone",
    "license": "by-sa",
    "license_version": "4.0",
    "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
    "attribution": "«Mosque at night» by Someone, CC BY-SA 4.0",
    "source": "wikimedia",
    "provider": "wikimedia",
    "width": 1920,
    "height": 1080,
    "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:Mosque.jpg",
    "filetype": "jpg",
}


def quiet(*a, **k):
    pass


class FakeHttp:
    """ردود وهمية من غير شبكة، وبيعد النداءات ويسجّل آخر params."""

    def __init__(self, payload=None, code=200, boom=None, raw=None):
        self.payload = payload
        self.code = code
        self.boom = boom
        self.raw = raw
        self.calls = 0
        self.params = None
        self.headers = None

    class _Response:
        def __init__(self, code, payload, raw):
            self.status_code = code
            self._payload = payload
            self._raw = raw

        def json(self):
            if self._raw is not None:
                raise ValueError(self._raw)
            return self._payload

    def get(self, url, params=None, headers=None, timeout=None, **k):
        self.calls += 1
        self.params = params
        self.headers = headers
        if self.boom:
            raise self.boom
        return self._Response(self.code, self.payload, self.raw)


class SearchTests(unittest.TestCase):
    def test_a_full_result_comes_back_with_its_license(self):
        http = FakeHttp({"results": [ITEM]})
        results = openverse.search("mosque", http=http, log=quiet)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["license"], "by-sa")
        self.assertIn("CC BY-SA", results[0]["attribution"])
        self.assertEqual(results[0]["width"], 1920)
        self.assertEqual(http.calls, 1)

    def test_the_query_and_the_page_go_to_the_api(self):
        http = FakeHttp({"results": [ITEM]})
        openverse.search("mosque at night", count=7, page=2, http=http, log=quiet)
        self.assertEqual(http.params["q"], "mosque at night")
        self.assertEqual(http.params["page_size"], 7)
        self.assertEqual(http.params["page"], 2)

    def test_a_license_filter_is_passed_through(self):
        http = FakeHttp({"results": [ITEM]})
        openverse.search("mosque", license="CC0", http=http, log=quiet)
        self.assertEqual(http.params["license"], "cc0")

    def test_count_is_capped(self):
        http = FakeHttp({"results": [ITEM]})
        openverse.search("mosque", count=5000, http=http, log=quiet)
        self.assertEqual(http.params["page_size"], 100)

    # ---------- الفشل المقفول ----------

    def test_a_result_without_a_license_is_dropped(self):
        bad = dict(ITEM)
        bad.pop("license")
        http = FakeHttp({"results": [bad, ITEM]})
        results = openverse.search("mosque", http=http, log=quiet)
        self.assertEqual([r["id"] for r in results], [ITEM["id"]])

    def test_a_result_without_a_url_is_dropped(self):
        bad = dict(ITEM, url="")
        http = FakeHttp({"results": [bad]})
        self.assertEqual(openverse.search("mosque", http=http, log=quiet), [])

    def test_an_empty_query_does_not_call_the_api(self):
        http = FakeHttp({"results": [ITEM]})
        self.assertEqual(openverse.search("   ", http=http, log=quiet), [])
        self.assertEqual(http.calls, 0)

    def test_a_network_error_is_an_empty_list(self):
        http = FakeHttp(boom=RuntimeError("no route"))
        self.assertEqual(openverse.search("mosque", http=http, log=quiet), [])

    def test_a_non_200_is_an_empty_list(self):
        http = FakeHttp({"results": [ITEM]}, code=429)
        self.assertEqual(openverse.search("mosque", http=http, log=quiet), [])

    def test_broken_json_is_an_empty_list(self):
        http = FakeHttp(raw="not json")
        self.assertEqual(openverse.search("mosque", http=http, log=quiet), [])

    def test_a_payload_without_results_is_an_empty_list(self):
        http = FakeHttp({"detail": "nope"})
        self.assertEqual(openverse.search("mosque", http=http, log=quiet), [])

    def test_a_result_that_is_not_a_dict_is_skipped(self):
        http = FakeHttp({"results": ["nope", ITEM]})
        self.assertEqual(len(openverse.search("mosque", http=http, log=quiet)), 1)

    # ---------- التوثيق ----------

    def test_a_token_is_sent_when_it_exists(self):
        import os
        old = os.environ.get("OPENVERSE_TOKEN")
        os.environ["OPENVERSE_TOKEN"] = "abc123"
        try:
            http = FakeHttp({"results": [ITEM]})
            openverse.search("mosque", http=http, log=quiet)
            self.assertEqual(http.headers.get("Authorization"), "Bearer abc123")
        finally:
            if old is None:
                os.environ.pop("OPENVERSE_TOKEN", None)
            else:
                os.environ["OPENVERSE_TOKEN"] = old

    def test_no_token_means_no_authorization_header(self):
        import os
        old = os.environ.pop("OPENVERSE_TOKEN", None)
        try:
            http = FakeHttp({"results": [ITEM]})
            openverse.search("mosque", http=http, log=quiet)
            self.assertNotIn("Authorization", http.headers)
        finally:
            if old is not None:
                os.environ["OPENVERSE_TOKEN"] = old


if __name__ == "__main__":
    unittest.main()
