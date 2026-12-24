#!/usr/bin/env python3
"""quran/bg.py: اختيار خلفيات المناظر الطبيعية."""
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import helpers  # noqa: F401

from autovideo.quran import bg


class Resp:
    def __init__(self, payload=None, content=b"", ok=True, text=""):
        self._p = payload or {}
        self.content = content
        self.ok = ok
        self.text = text
    def json(self):
        return self._p


HITS = {
    "video": [{"id": 1, "tags": "mountain nature", "pageURL": "https://p/1", "user": "u1",
               "videos": {"medium": {"url": "https://v/1.mp4", "width": 1920, "height": 1080,
                                     "thumbnail": "https://t/1.jpg"}}}],
    "photo": [{"id": 2, "tags": "forest trees", "pageURL": "https://p/2", "user": "u2",
               "largeImageURL": "https://i/2.jpg", "webformatURL": "https://t/2.jpg"}],
}


class FakeHttp:
    def __init__(self, hits=None):
        self.hits = hits or HITS
        self.urls = []
    def get(self, url, **kw):
        self.urls.append(url)
        if "pixabay.com/api/videos" in url:
            return Resp({"hits": self.hits["video"]})
        if "pixabay.com/api/" in url:
            return Resp({"hits": self.hits["photo"]})
        return Resp(content=b"x" * 20000)


class BgTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.used = os.path.join(self.tmp.name, "quran_used.json")
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work, exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_key_is_a_clean_exit(self):
        with self.assertRaises(SystemExit):
            bg.pick({}, 1, self.work, used_path=self.used)

    def test_picks_alternating_video_and_photo(self):
        # الترتيب بييجي من random.sample/shuffle، وكان بيخلي الاختبار يفشل مرة
        # ويمرّ مرة من غير ما يتغير كود. بنثبّت العشوائية هنا بدل ما نغيّر الإنتاج.
        http = FakeHttp()
        with mock.patch.object(bg.random, "sample", lambda xs, n: list(xs)[:n]), \
             mock.patch.object(bg.random, "shuffle", lambda xs: None):
            out = bg.pick({"pixabay_key": "k"}, 2, self.work, used_path=self.used,
                          http=http, vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertEqual([k for _, k in out], ["video", "photo"])
        for p, _ in out:
            self.assertTrue(os.path.getsize(p) > 10000)

    def test_a_work_path_that_contains_a_candidate_id_is_not_used(self):
        # مسار العمل كان بيتقارن بـ"in" مع الـuid، ​فمجلد مؤقت اسمه
        # فيه "p2" كان بيخلي الصورة تتحسب مستخدمة. الاختبار ده بيثبّت الحالة.
        work = os.path.join(self.tmp.name, "p2work")
        os.makedirs(work, exist_ok=True)
        with mock.patch.object(bg.random, "sample", lambda xs, n: list(xs)[:n]), \
             mock.patch.object(bg.random, "shuffle", lambda xs: None):
            out = bg.pick({"pixabay_key": "k"}, 2, work, used_path=self.used,
                          http=FakeHttp(), vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertEqual([k for _, k in out], ["video", "photo"])

    def test_banned_tags_are_skipped(self):
        hits = {"video": [dict(HITS["video"][0], tags="people dancing")],
                "photo": [dict(HITS["photo"][0], tags="city street")]}
        with self.assertRaises(SystemExit):
            bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used,
                    http=FakeHttp(hits), vision_fn=lambda c, t: True, log=lambda m: None)

    def test_vision_rejection_skips_the_hit(self):
        with self.assertRaises(SystemExit):
            bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used,
                    http=FakeHttp(), vision_fn=lambda c, t: False, log=lambda m: None)

    def test_used_ids_go_last_and_are_remembered(self):
        Path(self.used).write_text(json.dumps(["v1"]), encoding="utf-8")
        bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used, http=FakeHttp(),
                vision_fn=lambda c, t: True, log=lambda m: None)
        self.assertEqual(json.load(open(self.used)), ["v1"])

    def test_asset_callback_gets_pixabay_provenance(self):
        seen = []
        bg.pick({"pixabay_key": "k"}, 1, self.work, used_path=self.used, http=FakeHttp(),
                vision_fn=lambda c, t: True, asset_callback=seen.append, log=lambda m: None)
        self.assertEqual(seen[0]["provider"], "pixabay")
        self.assertEqual(seen[0]["license_status"], "review_required")
        self.assertEqual(seen[0]["license_name"], "Pixabay Content License")

    def test_clean_tags(self):
        self.assertTrue(bg._clean({"tags": "mountain lake"}))
        self.assertFalse(bg._clean({"tags": "portrait woman"}))
        self.assertFalse(bg._clean({"tags": "buddha temple"}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
