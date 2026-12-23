#!/usr/bin/env python3
"""الميديا لازم تطابق موضوع المشهد، مش أول كلمة في البحث.

الحالة اللي بيمنعها: مشهد عن راجل بيضحّك الناس اتحطّت عليه صورة ميركاتس،
ومشهد عن أصحاب الكهف اتحطّت عليه كورة منصهرة.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.media import images as I
from autovideo.media import relevance as R
from autovideo.media import stock_pick as S

LAUGHING = {"search_query": "comedy laughter crowd",
            "image_prompt": "a man laughing on a stage, warm light",
            "narration": "راجل خلّى الناس تضحك"}
CAVE = {"search_query": "cave rock entrance",
        "image_prompt": "dark cave entrance in a rocky mountain",
        "narration": "أصحاب الكهف دخلوا الكهف"}
MEERKATS = {"search_query": "meerkats standing desert",
            "image_prompt": "meerkats standing on sand",
            "narration": "الميركاتس واقفين"}


def _resp(payload=None, ok=True, code=200, content=b"", ctype="application/json"):
    class R:
        status_code = code
        headers = {"content-type": ctype}
        text = json.dumps(payload or {})
        def json(self):
            return payload or {}
        @property
        def content(self):
            return content
    r = R()
    r.ok = ok
    return r


class ScoreTests(unittest.TestCase):
    def test_a_candidate_with_no_overlap_is_rejected(self):
        rel = R.score(LAUGHING, "meerkat, animal, funny", "meerkats standing")
        self.assertTrue(rel["reject"])
        self.assertIn("no overlap", rel["reject"])

    def test_an_animal_in_a_scene_that_has_none_is_rejected(self):
        rel = R.score(LAUGHING, "laughter, meerkat, wildlife")
        self.assertTrue(rel["reject"])
        self.assertIn("animal", rel["reject"])

    def test_a_cave_scene_accepts_a_cave_image(self):
        rel = R.score(CAVE, "cave, rock, mountain, dark")
        self.assertEqual(rel["reject"], "")
        self.assertGreater(rel["score"], 0)
        self.assertIn("cave", rel["overlap"])

    def test_a_scene_about_an_animal_still_accepts_one(self):
        rel = R.score(MEERKATS, "meerkat, animal, wildlife, desert")
        self.assertEqual(rel["reject"], "")
        self.assertGreater(rel["score"], 0)

    def test_a_cartoon_in_a_documentary_scene_is_rejected(self):
        rel = R.score(CAVE, "cave, cartoon, illustration")
        self.assertTrue(rel["reject"])
        self.assertIn("cartoon", rel["reject"])

    def test_the_subject_comes_from_the_scene_not_from_a_generic_word(self):
        # «desert» موجودة في المرشح بس مش في موضوع المشهد
        rel = R.score(LAUGHING, "desert, sand")
        self.assertTrue(rel["reject"])


class PixabayPhotoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "0.jpg")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, hits, scene, query="comedy laughter"):
        def fake_get(url, **kw):
            if "pixabay.com/api" in url:
                return _resp({"hits": hits})
            return _resp(ok=True, code=200, content=b"x" * 9000,
                         ctype="image/jpeg")
        with mock.patch.object(I.requests, "get", fake_get):
            ok = I.try_pixabay(query, self.out, {"pixabay_key": "k"},
                               scene=scene, index=0, log=self.logs.append)
        return ok

    def test_a_laughing_scene_does_not_take_a_meerkat_photo(self):
        ok = self._run([{"id": 1, "tags": "meerkat, animal, funny",
                         "largeImageURL": "https://x/1.jpg"}], LAUGHING)
        self.assertFalse(ok)
        self.assertFalse(os.path.exists(self.out))
        self.assertTrue(any("rejected" in m for m in self.logs))
        self.assertTrue(any("neutral image" in m for m in self.logs))

    def test_a_cave_scene_takes_a_cave_photo(self):
        ok = self._run([{"id": 2, "tags": "cave, rock, mountain",
                         "largeImageURL": "https://x/2.jpg"}], CAVE,
                       query="cave rock")
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(self.out))
        self.assertTrue(any("accepted" in m for m in self.logs))

    def test_every_candidate_is_logged_with_its_tags_and_score(self):
        self._run([{"id": 3, "tags": "meerkat, animal", "largeImageURL": "https://x/3.jpg"},
                   {"id": 4, "tags": "laughter, stage", "largeImageURL": "https://x/4.jpg"}],
                  LAUGHING)
        joined = "\n".join(self.logs)
        self.assertIn("meerkat", joined)
        self.assertIn("score=", joined)


class StockVideoRelevanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.cfg = {"pixabay_key": "k", "video_res": "1920x1080"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_meerkat_clip_is_not_used_for_a_laughing_scene(self):
        hits = [{"id": i, "tags": "meerkat animal wildlife", "duration": 20,
                 "videos": {"large": {"url": "https://x/%d.mp4" % i}}} for i in range(3)]
        checked = []
        with mock.patch.object(S, "_search", lambda k, q, n=30: hits), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match",
                                  lambda *a: checked.append(1) or True):
            out = S._pick_pixabay(self.cfg, "m", self.work, "comedy",
                                  "comedy laughter", os.path.join(self.work, "0_src.mp4"),
                                  log=lambda *a: None, used=[], min_secs=11.0,
                                  scene=LAUGHING, index=0)
        self.assertIsNone(out)
        self.assertEqual(checked, [])


class NeutralImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_good_candidate_ends_in_a_neutral_image(self):
        logs = []
        path = I.neutral_image(0, LAUGHING, self.work, {"image_fallback": "none"},
                               None, lambda prompt, p: False, log=logs.append)
        self.assertEqual(path, os.path.join(self.work, "0.jpg"))
        self.assertTrue(os.path.getsize(path) > 1000)
        self.assertTrue(any("neutral image" in m for m in logs))

    def test_the_plain_backdrop_is_a_real_image(self):
        from PIL import Image
        path = os.path.join(self.work, "back.jpg")
        I.plain_backdrop(path, {"video_res": "1280x720"})
        with Image.open(path) as im:
            self.assertEqual(im.size, (1280, 720))


if __name__ == "__main__":
    unittest.main()
