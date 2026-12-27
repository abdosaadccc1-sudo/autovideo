#!/usr/bin/env python3
"""HadeethEnc: تنزيل حديث موثّق، كاش، وفشل مقفول.

القاعدة: أي حاجة ناقصة أو غلط = الحديث مش صالح = None. مفيش استثناء بيطلع.
"""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.script import hadeethenc

RECORD = {
    "id": "5907",
    "title": "تعاهدوا هذا القرآن",
    "hadeeth": ("عن أبي موسى الأشعري رضي الله عنه عن النبي صلى الله عليه وسلم قال: "
                "«تَعَاهَدُوا هَذَا الْقُرْآنَ، فَوَالَّذِي نَفْسُ مُحَمَّدٍ بِيَدِهِ "
                "لَهُوَ أَشَدُّ تَفَلُّتًا مِنَ الْإِبِلِ فِي عُقُلِهَا»."),
    "attribution": "متفق عليه",
    "grade": "صحيح",
    "reference": "صحيح مسلم (1/ 545) (791).",
    "explanation": "أمر النبي صلى الله عليه وسلم بمعاهدة القرآن.",
}


def quiet(*a, **k):
    pass


class FakeHttp:
    """ردود وهمية من غير شبكة، وبيعُد النداءات."""

    def __init__(self, payload=None, code=200, boom=None):
        self.payload = payload
        self.code = code
        self.boom = boom
        self.calls = 0

    def get(self, url, *a, **k):
        self.calls += 1
        if self.boom is not None:
            raise self.boom

        class R:
            status_code = self.code

            def json(_self):
                if isinstance(self.payload, Exception):
                    raise self.payload
                return self.payload

        return R()


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_a_good_record_is_returned_and_cached(self):
        http = FakeHttp(dict(RECORD))
        rec = hadeethenc.fetch("5907", http=http, log=quiet, directory=self.dir)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["grade"], "صحيح")
        self.assertEqual(rec["source"], "hadeethenc.com")
        path = hadeethenc.cache_path("5907", "ar", self.dir)
        self.assertTrue(os.path.exists(path))

    def test_the_cache_is_used_before_the_network(self):
        http = FakeHttp(dict(RECORD))
        hadeethenc.load("5907", http=http, log=quiet, directory=self.dir)
        self.assertEqual(http.calls, 1)
        http2 = FakeHttp(dict(RECORD))
        again = hadeethenc.load("5907", http=http2, log=quiet, directory=self.dir)
        self.assertIsNotNone(again)
        self.assertEqual(http2.calls, 0, "الكاش اشتغل من غير نداء تاني")

    def test_a_record_without_a_grade_is_dropped(self):
        bad = dict(RECORD)
        bad.pop("grade")
        self.assertIsNone(hadeethenc.fetch("5907", http=FakeHttp(bad), log=quiet,
                                           directory=self.dir))

    def test_a_record_without_a_reference_is_dropped(self):
        bad = dict(RECORD)
        bad["reference"] = "  "
        self.assertIsNone(hadeethenc.fetch("5907", http=FakeHttp(bad), log=quiet,
                                           directory=self.dir))

    def test_a_network_error_returns_none_without_raising(self):
        http = FakeHttp(boom=OSError("no network"))
        self.assertIsNone(hadeethenc.fetch("5907", http=http, log=quiet,
                                           directory=self.dir))

    def test_a_broken_json_body_returns_none(self):
        http = FakeHttp(payload=ValueError("not json"))
        self.assertIsNone(hadeethenc.fetch("5907", http=http, log=quiet,
                                           directory=self.dir))

    def test_an_http_error_returns_none(self):
        self.assertIsNone(hadeethenc.fetch("5907", http=FakeHttp(dict(RECORD), code=503),
                                           log=quiet, directory=self.dir))

    def test_a_non_object_response_returns_none(self):
        self.assertIsNone(hadeethenc.fetch("5907", http=FakeHttp([1, 2, 3]), log=quiet,
                                           directory=self.dir))

    def test_a_corrupt_cache_file_falls_back_to_the_network(self):
        path = hadeethenc.cache_path("5907", "ar", self.dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json")
        http = FakeHttp(dict(RECORD))
        rec = hadeethenc.load("5907", http=http, log=quiet, directory=self.dir)
        self.assertIsNotNone(rec)
        self.assertEqual(http.calls, 1)

    def test_a_cached_record_that_lost_a_field_is_refetched(self):
        path = hadeethenc.cache_path("5907", "ar", self.dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"id": "5907", "hadeeth": "نص"}, f, ensure_ascii=False)
        http = FakeHttp(dict(RECORD))
        rec = hadeethenc.load("5907", http=http, log=quiet, directory=self.dir)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["grade"], "صحيح")
        self.assertEqual(http.calls, 1)


class QuoteTests(unittest.TestCase):
    def test_a_contiguous_quote_passes(self):
        self.assertTrue(hadeethenc.quote_in(
            RECORD, "تعاهدوا هذا القرآن فوالذي نفس محمد بيده"))

    def test_the_quote_ignores_the_diacritics_of_the_source(self):
        self.assertTrue(hadeethenc.quote_in(
            RECORD, "لهو أشد تفلتا من الإبل في عقلها"))

    def test_a_changed_word_fails(self):
        self.assertFalse(hadeethenc.quote_in(
            RECORD, "تعاهدوا هذا القرآن فوالذي نفس علي بيده"))

    def test_a_short_quote_fails(self):
        self.assertFalse(hadeethenc.quote_in(RECORD, "تعاهدوا هذا القرآن"))

    def test_a_missing_record_fails_closed(self):
        self.assertFalse(hadeethenc.quote_in(None, "تعاهدوا هذا القرآن فوالذي نفس محمد بيده"))


if __name__ == "__main__":
    unittest.main()
