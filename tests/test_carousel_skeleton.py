#!/usr/bin/env python3
"""هيكل الكاروسيل: المولّد والمسار والسجل. الستايل مش نهائي."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.carousel import build as carousel_build
from autovideo.carousel import slides_from_job


class CarouselSkeletonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.rendered = []

    def tearDown(self):
        self.tmp.cleanup()

    def render(self, text, out=None):
        self.rendered.append(text)
        with open(out, "wb") as f:
            f.write(b"x" * 100)
        return out

    def job(self):
        return {"title": "عنوان", "topic": "موضوع",
                "scenes": [{"narration": "أول مشهد"}, {"narration": "تاني مشهد"}]}

    def test_off_by_default(self):
        job = self.job()
        self.assertEqual(carousel_build(job, self.work, cfg={}, render=self.render,
                                        log=lambda *a: None), [])
        self.assertNotIn("carousel", job)
        self.assertEqual(self.rendered, [])

    def test_enabled_writes_the_slides_and_records_them(self):
        job = self.job()
        paths = carousel_build(job, self.work, cfg={"carousel_enabled": True,
                                                    "carousel_slides": 3},
                               render=self.render, log=lambda *a: None)
        self.assertEqual(len(paths), 3)
        for p in paths:
            self.assertTrue(os.path.exists(p))
        self.assertEqual(job["carousel"]["count"], 3)
        self.assertEqual(len(job["carousel"]["slides"]), 3)
        self.assertTrue(os.path.exists(job["carousel"]["manifest"]))

    def test_slide_texts_come_from_scenes_then_the_title(self):
        texts = slides_from_job(self.job(), 4)
        self.assertEqual(texts[0], "أول مشهد")
        self.assertEqual(texts[1], "تاني مشهد")
        self.assertEqual(texts[2], "عنوان")
        self.assertEqual(len(texts), 4)          # الناقص بيتكرر بآخر نص

    def test_the_manifest_lists_every_slide(self):
        job = self.job()
        carousel_build(job, self.work, cfg={"carousel_enabled": True,
                                            "carousel_slides": 2},
                       render=self.render, log=lambda *a: None)
        with open(job["carousel"]["manifest"], encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual([s["text"] for s in data["slides"]], ["أول مشهد", "تاني مشهد"])

    def test_a_job_without_text_does_nothing(self):
        job = {"scenes": []}
        self.assertEqual(carousel_build(job, self.work, cfg={"carousel_enabled": True},
                                        render=self.render, log=lambda *a: None), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
