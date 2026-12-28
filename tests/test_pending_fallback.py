#!/usr/bin/env python3
"""الخطة البديلة: سكربت جاهز في ملف ثابت، وصور جاهزة في مجلد ثابت.

الموديل الأول زي ما هو. السكربت الجاهز مايتقريش غير لما كل الموديلات ترمي
QuotaStop، والصور الجاهزة ما تتقريش غير لما Cloudflare وPollinations يقعوا.
ولو الملف أو المجلد مش موجود، السلوك القديم بالظبط.
"""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from PIL import Image

from autovideo import config, history
from autovideo.errors import QuotaStop
from autovideo.media import images as media_images
from autovideo.media import pending_images
from autovideo.pipeline import job as J
from autovideo.script import pending

SCRIPT = {"topic": "ألغاز البحر (Sea mysteries)", "title": "عنوان جاهز",
          "thumb_text": "نص الغلاف", "description": "وصف جاهز",
          "tags": ["بحر"], "hashtags": ["#بحر"],
          "scenes": [{"chapter": "أ", "narration": "مشهد أول جاهز",
                      "image_prompt": "a sea", "search_query": "sea"},
                     {"chapter": "ب", "narration": "مشهد تاني جاهز",
                      "image_prompt": "a boat", "search_query": "boat"}]}


def _image(path, size=(800, 600)):
    """صورة فيها تدرّج، عشان تعدّي فحص img_ok (مش لون واحد)."""
    grad = Image.linear_gradient("L").resize(size).convert("RGB")
    grad.save(path, "JPEG", quality=92)


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.work = os.path.join(self.base, "work")
        os.makedirs(self.work)
        self._orig = (config.BASE, history.HIST_FILE, J.config.CUSTOM_FILE)
        config.BASE = self.base
        history.HIST_FILE = os.path.join(self.base, "history.json")
        J.config.CUSTOM_FILE = os.path.join(self.base, "custom_settings.json")
        self.state = {}
        self.saved = []
        self.cfg = {"scenes": 2, "words": 60, "proofread": False,
                    "video_res": "1280x720"}

    def tearDown(self):
        config.BASE, history.HIST_FILE, J.config.CUSTOM_FILE = self._orig
        self.tmp.cleanup()

    def save(self, st):
        self.saved.append(json.loads(json.dumps(st)))


class PendingScriptTests(_Base):
    def write(self, data, name="pending_script.json"):
        d = os.path.join(self.base, "scripts")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            if isinstance(data, str):
                f.write(data)
            else:
                json.dump(data, f, ensure_ascii=False)
        return p

    def custom(self, minutes=1):
        return {"topic": "ألغاز البحر", "scenes": 2, "minutes": minutes,
                "upload_yt": True, "save_local": True}

    def test_path_is_the_repo_scripts_folder(self):
        self.assertEqual(pending.path(self.cfg),
                         os.path.join(self.base, "scripts", "pending_script.json"))

    def test_missing_file_returns_none(self):
        logs = []
        self.assertIsNone(pending.load(self.cfg, log=logs.append))
        self.assertIn("not found", logs[0])

    def test_broken_json_returns_none(self):
        self.write("{not json")
        logs = []
        self.assertIsNone(pending.load(self.cfg, log=logs.append))
        self.assertIn("could not be read", logs[0])

    def test_missing_fields_are_named(self):
        self.write({"topic": "x", "scenes": [{"narration": "نص"}]})
        problems = pending.check({"topic": "x", "scenes": [{"narration": "نص"}]})
        self.assertIn("missing 'title'", problems)
        self.assertIn("scene 1: missing 'image_prompt'", problems)
        logs = []
        self.assertIsNone(pending.load(self.cfg, log=logs.append))
        self.assertIn("not usable", logs[0])

    def test_valid_file_is_loaded(self):
        self.write(SCRIPT)
        d = pending.load(self.cfg, log=lambda m: None)
        self.assertEqual(d["title"], SCRIPT["title"])
        self.assertEqual(len(d["scenes"]), 2)

    def test_job_builds_from_the_ready_script_when_all_models_fail(self):
        self.write(SCRIPT)
        calls = []

        def gem(prompt):
            calls.append(prompt)
            raise QuotaStop("Gemini quota exhausted (429)")

        job = J.new_job(self.state, self.save, custom=self.custom(), cfg=self.cfg,
                        gemini_fn=gem)
        self.assertEqual(len(calls), 1, "the model is still asked first")
        self.assertEqual(job["title"], SCRIPT["title"])
        self.assertEqual([s["narration"] for s in job["scenes"]],
                         ["مشهد أول جاهز", "مشهد تاني جاهز"])
        self.assertEqual(job["scenes"][0]["image_prompt"], "a sea")
        self.assertTrue(job["fact_check_skipped"],
                        "a ready script is not fact-checked, and the job says so")
        self.assertTrue(self.saved)

    def test_job_stops_as_before_when_there_is_no_file(self):
        def gem(prompt):
            raise QuotaStop("Gemini quota exhausted (429)")

        with self.assertRaises(QuotaStop):
            J.new_job(self.state, self.save, custom=self.custom(), cfg=self.cfg,
                      gemini_fn=gem)

    def test_job_stops_as_before_when_the_file_is_broken(self):
        self.write({"topic": "x", "scenes": []})

        def gem(prompt):
            raise QuotaStop("Gemini quota exhausted (429)")

        with self.assertRaises(QuotaStop):
            J.new_job(self.state, self.save, custom=self.custom(), cfg=self.cfg,
                      gemini_fn=gem)

    def test_a_short_ready_script_is_built_at_its_own_length(self):
        self.write(SCRIPT)

        def gem(prompt):
            raise QuotaStop("Gemini quota exhausted (429)")

        job = J.new_job(self.state, self.save, custom=self.custom(minutes=10),
                        cfg=self.cfg, gemini_fn=gem)
        self.assertLess(job["requested_secs"], 600,
                        "the requested length is lowered to what the script fills")
        self.assertLessEqual(job["target_secs"], job["requested_secs"])


class PendingImagesTests(_Base):
    def folder(self):
        d = os.path.join(self.base, "assets", "pending_images")
        os.makedirs(d, exist_ok=True)
        return d

    def test_order_is_numeric_not_alphabetical(self):
        d = self.folder()
        for name in ("10.jpg", "2.jpg", "001.jpg"):
            _image(os.path.join(d, name))
        names = [os.path.basename(p) for p in pending_images.images(self.cfg)]
        self.assertEqual(names, ["001.jpg", "2.jpg", "10.jpg"])

    def test_pick_restarts_from_the_first_image(self):
        d = self.folder()
        for name in ("001.jpg", "002.jpg"):
            _image(os.path.join(d, name))
        picks = [os.path.basename(pending_images.pick(i, self.cfg))
                 for i in (0, 1, 2, 3)]
        self.assertEqual(picks, ["001.jpg", "002.jpg", "001.jpg", "002.jpg"])

    def test_empty_folder_means_no_change(self):
        os.makedirs(os.path.join(self.base, "assets", "pending_images"))
        self.assertEqual(pending_images.images(self.cfg), [])
        self.assertFalse(pending_images.use(0, self.work, self.cfg,
                                            log=lambda m: None))

    def test_missing_folder_means_no_change(self):
        self.assertEqual(pending_images.images(self.cfg), [])
        self.assertFalse(pending_images.use(0, self.work, self.cfg,
                                            log=lambda m: None))

    def test_use_writes_the_scene_frame_at_video_size(self):
        d = self.folder()
        _image(os.path.join(d, "001.png"), (900, 900))
        logs = []
        self.assertTrue(pending_images.use(0, self.work, self.cfg, log=logs.append))
        path = os.path.join(self.work, "0.jpg")
        with Image.open(path) as im:
            self.assertEqual(im.size, (1280, 720))
        self.assertTrue(any(m.startswith("PENDING IMAGES: scene 1 uses")
                            for m in logs))

    def test_make_image_uses_the_ready_image_when_both_providers_fail(self):
        d = self.folder()
        _image(os.path.join(d, "001.jpg"))
        scene = {"narration": "مشهد أول", "image_prompt": "a sea",
                 "search_query": "sea"}
        providers = {"cf_image": lambda prompt, path: False}
        cfg = dict(self.cfg, image_fallback="none")
        got = media_images.make_image(0, scene, self.work, cfg, None, providers)
        self.assertEqual(got, "image")
        self.assertTrue(os.path.isfile(os.path.join(self.work, "0.jpg")))

    def test_make_image_never_fails_and_never_takes_a_neighbour_image(self):
        # قاعدة عبود: النشر ميتوقفش. مفيش صورة جاهزة ومفيش مزود = تدرّج بلون
        # المشهد، مش فشل ومش صورة مشهد تاني.
        scene = {"narration": "مشهد أول", "image_prompt": "a sea",
                 "search_query": "sea"}
        providers = {"cf_image": lambda prompt, path: False}
        cfg = dict(self.cfg, image_fallback="none", allow_media_reuse=False)
        got = media_images.make_image(0, scene, self.work, cfg, None, providers)
        self.assertEqual(got, "image")
        self.assertEqual(scene.get("image_source"), "backdrop")
        self.assertTrue(os.path.isfile(os.path.join(self.work, "0.jpg")))


if __name__ == "__main__":
    unittest.main()
