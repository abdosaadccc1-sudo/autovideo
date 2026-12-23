#!/usr/bin/env python3
"""فيديو ستوك: القايمة البيضاء للأنواع، حدود الفحص، والنسبة في الوصف."""
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import config
from autovideo.media import images as I
from autovideo.media import stock_pick as S
from autovideo.publish import desc


class VideoOkTests(unittest.TestCase):
    def test_nature_scene_is_allowed(self):
        ok, why = S.video_ok({"search_query": "desert dunes",
                              "image_prompt": "sand dunes under a golden sky"})
        self.assertTrue(ok, why)

    def test_people_and_battles_are_never_allowed(self):
        for scene in ({"search_query": "battle of badr soldiers"},
                      {"search_query": "mosque at night"},
                      {"search_query": "prophet companion"},
                      {"search_query": "crowd of people"}):
            ok, why = S.video_ok(scene)
            self.assertFalse(ok, scene)
            self.assertTrue(why)

    def test_unrelated_subject_is_not_allowed(self):
        ok, _ = S.video_ok({"search_query": "ancient manuscript",
                            "image_prompt": "old paper and ink"})
        self.assertFalse(ok)


class UsedListTests(unittest.TestCase):
    def test_used_ids_live_on_the_job_list(self):
        used = []
        S._save_used(used, {"1", "2"})
        S._save_used(used, {"2", "3"})
        self.assertEqual(sorted(used), ["1", "2", "3"])
        self.assertEqual(S._load_used(used), {"1", "2", "3"})

    def test_the_list_is_capped(self):
        used = []
        S._save_used(used, {str(i) for i in range(500)})
        self.assertLessEqual(len(used), 400)


class PixabayPickTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.cfg = {"pixabay_key": "k", "video_res": "1920x1080"}

    def tearDown(self):
        self.tmp.cleanup()

    def hits(self, duration=20, n=8):
        return [{"id": i, "tags": "desert dunes", "duration": duration,
                 "pageURL": "https://pixabay.com/videos/%d" % i, "user": "u",
                 "videos": {"large": {"url": "https://x/%d.mp4" % i}}} for i in range(n)]

    def test_vision_checks_are_capped_at_three(self):
        checked = []
        with mock.patch.object(S, "_search", lambda k, q, n=30: self.hits()), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match",
                                  lambda *a: checked.append(1) or False):
            out = S._pick_pixabay(self.cfg, "m", self.work, "desert", "desert dunes",
                                  os.path.join(self.work, "0_src.mp4"), log=lambda *a: None,
                                  used=[], min_secs=11.0)
        self.assertIsNone(out)
        self.assertEqual(len(checked), 3)

    def test_short_clips_are_skipped(self):
        checked = []
        with mock.patch.object(S, "_search", lambda k, q, n=30: self.hits(duration=5)), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match",
                                  lambda *a: checked.append(1) or True):
            out = S._pick_pixabay(self.cfg, "m", self.work, "desert", "desert dunes",
                                  os.path.join(self.work, "0_src.mp4"), log=lambda *a: None,
                                  used=[], min_secs=11.0)
        self.assertIsNone(out)
        self.assertEqual(checked, [])


class DedupeTests(unittest.TestCase):
    """مقطع واحد مايتاخدش مرتين في نفس الفيديو، ولا لما مشهدين يتنفذوا مع بعض."""

    def setUp(self):
        S._release_claims()
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.cfg = {"pixabay_key": "k", "video_res": "1280x720"}
        self.logs = []

    def tearDown(self):
        S._release_claims()
        self.tmp.cleanup()

    def hits(self, n=4, duration=20):
        return [{"id": i, "tags": "desert dunes", "duration": duration,
                 "pageURL": "https://pixabay.com/videos/%d" % i, "user": "u",
                 "videos": {"large": {"url": "https://x/%d.mp4" % i}}} for i in range(n)]

    def _pick(self, used, out_name, hits=None, delay=0.0):
        class R:
            ok = True
            content = b"x" * 20000

        def fake_get(url, **kw):
            if delay:
                import time
                time.sleep(delay)
            return R()

        with mock.patch.object(S, "_search", lambda k, q, n=30: hits or self.hits()), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match", lambda *a: True), \
                mock.patch.object(S.requests, "get", fake_get):
            return S._pick_pixabay(self.cfg, "m", self.work, "desert", "desert dunes",
                                   os.path.join(self.work, out_name), log=self.logs.append,
                                   used=used, min_secs=5.0, index=0)

    def test_a_used_clip_is_never_picked_again(self):
        used = []
        first = self._pick(used, "0_src.mp4")
        self.assertTrue(first)
        self.assertEqual(used, ["0"])
        second = self._pick(used, "1_src.mp4")
        self.assertTrue(second)
        self.assertEqual(used, ["0", "1"], "المقطع التاني مش نفس الأول")

    def test_no_unused_clip_falls_back_to_an_image(self):
        used = ["0", "1", "2", "3"]
        out = self._pick(used, "2_src.mp4")
        self.assertIsNone(out)
        self.assertTrue(any("no unused clip for scene 1, using an image instead" in m
                            for m in self.logs), self.logs)

    def test_parallel_scenes_do_not_get_the_same_clip(self):
        used = []
        results = {}

        def run(name):
            results[name] = self._pick(used, name, delay=0.05)

        t1 = threading.Thread(target=run, args=("a_src.mp4",))
        t2 = threading.Thread(target=run, args=("b_src.mp4",))
        t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(len([v for v in results.values() if v]), 2)
        self.assertEqual(sorted(used), ["0", "1"], "كل مشهد خد مقطع مختلف")


class MakeImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self._orig = config.BASE
        config.BASE = self.work

    def tearDown(self):
        config.BASE = self._orig
        self.tmp.cleanup()

    def test_nature_scene_prefers_a_clip(self):
        calls = []

        def fake_stock(query, path, **kw):
            calls.append(kw)
            with open(path, "wb") as f:
                f.write(b"x" * 20000)
            return path

        scene = {"search_query": "desert dunes", "narration": "كلمات " * 25,
                 "image_prompt": "sand dunes at sunset"}
        kind = I.make_image(0, scene, work=self.work, cfg={},
                            providers={"stock_video": fake_stock})
        self.assertEqual(kind, "video")
        self.assertIn("min_secs", calls[0])
        self.assertGreater(calls[0]["min_secs"], 5)

    def test_people_scene_falls_back_to_a_still(self):
        called = []

        def fake_stock(query, path, **kw):
            called.append(1)
            return None

        def fake_cf(prompt, path):
            with open(path, "wb") as f:
                f.write(b"x" * 8000)
            return True

        scene = {"search_query": "battle soldiers", "narration": "كلمات " * 25,
                 "image_prompt": "two armies fighting"}
        with mock.patch.object(I, "img_ok", lambda p: True):
            kind = I.make_image(0, scene, work=self.work, cfg={},
                                providers={"stock_video": fake_stock, "cf_image": fake_cf})
        self.assertEqual(kind, "image")
        self.assertEqual(called, [])

    def test_stock_video_key_off_skips_the_clip(self):
        called = []

        def fake_stock(query, path, **kw):
            called.append(1)
            return None

        def fake_cf(prompt, path):
            with open(path, "wb") as f:
                f.write(b"x" * 8000)
            return True

        scene = {"search_query": "desert dunes", "image_prompt": "sand dunes"}
        with mock.patch.object(I, "img_ok", lambda p: True):
            kind = I.make_image(0, scene, work=self.work,
                                cfg={"stock_video": False},
                                providers={"stock_video": fake_stock, "cf_image": fake_cf})
        self.assertEqual(kind, "image")
        self.assertEqual(called, [])


class CreditsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (config.BASE, config.WORK)
        config.BASE = self.tmp.name
        config.WORK = self.tmp.name

    def tearDown(self):
        (config.BASE, config.WORK) = self._orig
        self.tmp.cleanup()

    def test_clips_and_photos_get_their_own_headers(self):
        with open(os.path.join(self.tmp.name, "credits.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{"title": "Pyramids", "artist": "A", "license": "CC BY",
                        "url": "https://commons/1"},
                       {"title": "desert, dunes", "artist": "u",
                        "license": "Pixabay Content License",
                        "url": "https://pixabay.com/videos/7",
                        "provider": "pixabay", "kind": "video"}], f)
        out = desc._base_desc({"description": "وصف", "chapters": []})
        self.assertIn("ويكيميديا", out)
        self.assertIn("Pixabay", out)
        self.assertIn("desert, dunes", out)
        self.assertIn("Pyramids", out)

    def test_a_clip_credit_has_a_title(self):
        hit = {"tags": "desert, dunes", "user": "someone",
               "pageURL": "https://pixabay.com/videos/7"}
        S._add_video_credit(self.tmp.name, hit, "https://x/7.mp4")
        with open(os.path.join(self.tmp.name, "credits.json"), encoding="utf-8") as f:
            rec = json.load(f)[0]
        self.assertEqual(rec["kind"], "video")
        self.assertEqual(rec["title"], "desert, dunes")
        self.assertEqual(rec["license"], "Pixabay Content License")


if __name__ == "__main__":
    unittest.main(verbosity=2)

class SimplerQueryTests(unittest.TestCase):
    """البحث الفاضي بيتبعه استعلام أبسط، واللوج بيقول الاستعلام اللي جاب المقطع."""

    def test_the_picker_retries_with_a_simpler_query(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = tmp.name
        asked = []

        def fake_search(key, q, n=30):
            asked.append(q)
            if q == "desert ruins":
                return []
            return [{"id": 7, "tags": "sand dunes desert", "duration": 20,
                     "pageURL": "https://pixabay.com/videos/7", "user": "u",
                     "videos": {"large": {"url": "https://x/7.mp4"}}}]

        class R:
            ok = True
            content = b"x" * 20000

        logs = []
        with mock.patch.object(S, "_search", fake_search), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match", lambda *a: True), \
                mock.patch.object(S.requests, "get", lambda url, **k: R()):
            out = S._pick_pixabay({"pixabay_key": "k", "video_res": "1280x720"}, "m", work,
                                  "desert", "desert ruins",
                                  os.path.join(work, "0_src.mp4"),
                                  log=logs.append, used=[], min_secs=5.0, index=0)
        self.assertTrue(out)
        self.assertGreaterEqual(len(asked), 2, "جرّب استعلام أبسط بعد ما الأول رجع فاضي")
        self.assertEqual(asked[0], "desert ruins")
        self.assertTrue(any("query='ruins'" in m for m in logs), logs)

    def test_simpler_queries_shorten_the_phrase(self):
        self.assertEqual(S._simpler_queries("desert ruins", "desert"),
                         ["desert ruins", "ruins", "desert"])
        self.assertEqual(S._simpler_queries("sand dunes at sunset", ""),
                         ["sand dunes at sunset", "sunset", "sand"])

class ClimateGuardTests(unittest.TestCase):
    """مقطع من مناخ تاني بيترفض: غابة ثلجية في فيديو صحراوي مش «طبيعة»."""

    def setUp(self):
        S._release_claims()
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.cfg = {"pixabay_key": "k", "video_res": "1280x720"}

    def tearDown(self):
        S._release_claims()
        self.tmp.cleanup()

    def _hit(self, vid, tags):
        return {"id": vid, "tags": tags, "duration": 20,
                "pageURL": "https://pixabay.com/videos/%d" % vid, "user": "u",
                "videos": {"large": {"url": "https://x/%d.mp4" % vid}}}

    def _pick(self, scene, results, logs):
        class R:
            ok = True
            content = b"x" * 20000

        with mock.patch.object(S, "_search", lambda k, q, n=30: results.get(q, [])), \
                mock.patch.object(S, "_thumb_bytes", lambda h: b"img"), \
                mock.patch.object(S, "_vision_match", lambda *a: True), \
                mock.patch.object(S.requests, "get", lambda url, **k: R()):
            return S._pick_pixabay(self.cfg, "m", self.work, "Islamic history",
                                   scene.get("search_query") or "desert dunes",
                                   os.path.join(self.work, "0_src.mp4"),
                                   log=logs.append, used=[], min_secs=5.0, index=3,
                                   scene=scene)

    def test_forest_clip_is_rejected_for_a_desert_scene(self):
        # تشغيل #35: مشهد اتفسّر غابة ورجع مقطع غابة ثلجية لفيديو صحراوي
        scene = {"narration": "قافلة تعبر الصحراء في الظهيرة", "search_query": "forest trees"}
        logs = []
        out = self._pick(scene, {"forest trees": [self._hit(1, "forest trees snow")],
                                 "trees": [self._hit(2, "trees snow")]}, logs)
        self.assertIsNone(out, "مفيش مقطع مناسب، المشهد يكمل بصورة")
        text = " | ".join(logs)
        self.assertIn("stock scene 4: type forest", text)
        self.assertIn("rejected (climate mismatch)", text)
        self.assertIn("trying trees", text)

    def test_a_cold_candidate_is_skipped_and_the_arid_one_wins(self):
        scene = {"narration": "قافلة تعبر الصحراء", "search_query": "desert dunes"}
        logs = []
        out = self._pick(scene, {"desert dunes": [self._hit(7, "forest trees snow"),
                                                  self._hit(8, "desert dunes")]}, logs)
        self.assertTrue(out)
        self.assertTrue(any("accepted (query='desert dunes'" in m for m in logs), logs)

    def test_a_cold_scene_may_use_a_forest_clip(self):
        scene = {"narration": "في الشتاء القارس وسط الثلوج", "search_query": "forest trees"}
        logs = []
        out = self._pick(scene, {"forest trees": [self._hit(5, "forest trees snow")]}, logs)
        self.assertTrue(out)
        self.assertFalse(any("climate mismatch" in m for m in logs), logs)
