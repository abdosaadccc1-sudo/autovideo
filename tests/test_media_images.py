#!/usr/bin/env python3
"""media/images.py: قبول الصور، وترتيب اختيار المصدر، من غير أي نت."""
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.media import images as I


def make_jpg(path, size=(800, 450), noisy=True):
    """صورة بتفاصيل (تدرّج) أو صورة لون واحد، عشان نختبر قبول الصور."""
    from PIL import Image
    if noisy:
        im = Image.linear_gradient("L").resize(size).convert("RGB")
    else:
        im = Image.new("RGB", size, (40, 60, 90))
    im.save(path, format="JPEG", quality=90)
    return path


class StyleTests(unittest.TestCase):
    def test_style_defaults_to_the_documentary_look(self):
        self.assertEqual(I.style_for(None, {}), I.DEFAULT_IMAGE_STYLE)
        self.assertEqual(I.style_for("job style", {}), "job style")
        self.assertEqual(I.style_for(None, {"image_style": "cfg style"}), "cfg style")

    def test_config_style_wins_over_the_job_style(self):
        # الستايل المشترك في الإعدادات بيكسب، عشان كل المشاهد بنفس الشكل
        self.assertEqual(I.style_for("job style", {"image_style": "cfg style"}),
                         "cfg style")

    def test_prompt_keeps_scene_prompt_and_adds_style(self):
        p = I.prompt_for({"image_prompt": "a desert"}, "STYLE")
        self.assertTrue(p.startswith("a desert, STYLE"))
        self.assertIn("no text", p)


class PromptCapTests(unittest.TestCase):
    """الستايل ثابت لكل صورة، والوصف الطويل بيتقص من غير ما القواعد الثابتة تتقطع."""

    def test_style_suffix_is_appended_to_every_prompt(self):
        cfg = {"image_style": "CFGSTYLE"}
        style = I.style_for(None, cfg)
        for scene in ({"image_prompt": "a desert"}, {"image_prompt": "old city gate"}):
            p = I.prompt_for(scene, style, cfg=cfg)
            self.assertIn("CFGSTYLE", p)
            self.assertIn("no faces", p)
            self.assertIn("no modern objects", p)

    def test_long_prompt_is_capped_and_logged(self):
        long_prompt = " ".join(["word"] * 80)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            p = I.prompt_for({"image_prompt": long_prompt}, "STYLE",
                             cfg={"image_prompt_max": 200})
        self.assertIn("IMAGE prompt shortened:", buf.getvalue())
        body = p.split(", STYLE")[0]
        self.assertLessEqual(len(body), 200)
        self.assertTrue(all(w == "word" for w in body.split()), "مقطوعة على حد كلمة")

    def test_hard_rules_survive_truncation(self):
        long_prompt = " ".join(["word"] * 80)
        with contextlib.redirect_stdout(io.StringIO()):
            p = I.prompt_for({"image_prompt": long_prompt}, "STYLE",
                             cfg={"image_prompt_max": 40})
        for rule in ("no text", "no watermark", "no people", "no faces"):
            self.assertIn(rule, p)

    def test_cap_is_configurable(self):
        with contextlib.redirect_stdout(io.StringIO()):
            p = I.prompt_for({"image_prompt": "a very long description of a desert at night"},
                             "STYLE", cfg={"image_prompt_max": 10})
        self.assertLessEqual(len(p.split(", STYLE")[0]), 10)


class AiShotsTests(unittest.TestCase):
    """صورة واحدة لكل مشهد، ومرساة الموضوع في أول البرومبت."""

    def test_one_image_per_scene_with_the_anchor(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        calls = []

        def fake_cf(prompt, path):
            calls.append(prompt)
            make_jpg(path)
            return True

        ok = I.ai_shots(0, {"image_prompt": "date palms by a river"}, work=tmp.name,
                        cfg={}, style="STYLE", cf_image_fn=fake_cf, anchor="ANCHOR")
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("ANCHOR"))
        self.assertIn("date palms by a river", calls[0])

    def test_prompt_anchor_goes_first(self):
        p = I.prompt_for({"image_prompt": "a desert"}, "STYLE", anchor="TOPIC")
        self.assertTrue(p.startswith("TOPIC. a desert"))

    def test_generated_image_provenance_is_review_required_and_prompt_is_not_saved(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "scene.jpg")
        make_jpg(path)
        recorded = []
        ok = I._record_generated_image(
            {"asset_callback": recorded.append},
            {"ai_horde_enabled": True, "image_provider_order": "horde_first",
             "image_fallback": "none"},
            2, path, "ai_shots")
        self.assertTrue(ok)
        self.assertEqual(len(recorded), 1)
        asset = recorded[0]
        self.assertEqual(asset["license_status"], "review_required")
        self.assertEqual(asset["role"], "scene_background")
        self.assertEqual(asset["scene"], 3)
        self.assertEqual(asset["provider_candidates"], ["ai_horde", "cloudflare"])
        self.assertTrue(asset["source_id"].startswith("sha256:"))
        self.assertNotIn("prompt", asset)


class ImageRetryCapTests(unittest.TestCase):
    """صورة واحدة ما تقدرش تعلّق التشغيل كله: محاولتين بمهلة قصيرة."""

    def test_retries_are_capped_and_fall_back(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = tmp.name
        make_jpg(os.path.join(d, "0.jpg"))          # صورة المشهد السابق للاحتياطي

        seen = []

        class R:
            status_code = 429
            ok = False

        def fake_get(url, timeout=None):
            seen.append(timeout)
            return R()

        sleeps = []
        # وضع pollinations: هو الوضع الوحيد اللي بيسمح بصورة بديلة أو إعادة
        # استخدام صورة المشهد السابق (none بيفشّل المشهد، وهو الافتراضي)
        with mock.patch.object(I.requests, "get", fake_get), \
                mock.patch.object(I.time, "sleep", sleeps.append):
            path = I.ai_image(1, {"narration": "x"}, work=d,
                              cfg={"image_fallback": "pollinations"})
        # محاولة + 2 إعادة (image_fallback_retries=2)، وبينهم مهلة قصيرة
        self.assertEqual(len(seen), 3)
        self.assertTrue(all(t == I.IMAGE_TIMEOUT for t in seen))
        self.assertEqual(sleeps, [5.0, 5.0])
        self.assertTrue(os.path.isfile(path))


class ImgOkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_rejects_flat_image(self):
        p = make_jpg(os.path.join(self.tmp.name, "flat.jpg"), noisy=False)
        self.assertFalse(I.img_ok(p), "a flat colour image has no detail")

    def test_rejects_small_image(self):
        p = make_jpg(os.path.join(self.tmp.name, "small.jpg"), size=(320, 180))
        self.assertFalse(I.img_ok(p))

    def test_accepts_detailed_image(self):
        p = make_jpg(os.path.join(self.tmp.name, "good.jpg"))
        self.assertTrue(I.img_ok(p))

    def test_missing_file_is_false(self):
        self.assertFalse(I.img_ok("/nonexistent.jpg"))


class MakeImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.cfg = {"ai_first": True}
        self.scene = {"image_prompt": "a desert", "search_query": "desert"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_ai_first_uses_cloudflare_shots(self):
        def cf(prompt, path):
            make_jpg(path)
            return True
        kind = I.make_image(0, self.scene, work=self.work, cfg=self.cfg,
                            providers={"cf_image": cf})
        self.assertEqual(kind, "image")
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.jpg")))

    def test_stock_video_wins_when_ai_first_is_off(self):
        def stock(query, out):
            open(out, "wb").write(b"x" * 20000)
            return True
        make_jpg(os.path.join(self.work, "0.jpg"))
        kind = I.make_image(0, self.scene, work=self.work,
                            cfg={"ai_first": False}, providers={"stock_video": stock})
        self.assertEqual(kind, "video")
        self.assertFalse(os.path.exists(os.path.join(self.work, "0.jpg")),
                         "the still is removed when a stock video is used")

    def test_prompt_is_logged_once_per_scene(self):
        def cf(prompt, path):
            make_jpg(path)
            return True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            I.make_image(0, self.scene, work=self.work,
                         cfg={"ai_first": True, "image_style": "CFGSTYLE"},
                         providers={"cf_image": cf})
        lines = [l for l in buf.getvalue().splitlines()
                 if l.startswith("IMAGE prompt scene 1:")]
        self.assertEqual(len(lines), 1, "سطر واحد بس لكل مشهد")
        self.assertIn("CFGSTYLE", lines[0])
        self.assertIn("a desert", lines[0])

    def test_no_keys_means_no_pixabay_or_unsplash(self):
        out = os.path.join(self.work, "x.jpg")
        self.assertFalse(I.try_pixabay("desert", out, cfg={}))
        self.assertFalse(I.try_unsplash("desert", out, cfg={}))


if __name__ == "__main__":
    unittest.main(verbosity=2)

class ReuseTests(unittest.TestCase):
    """مفيش ميديا للمشهد: نعيد استخدام ميديا جار بقص مختلف، ومش بنكرر اللقطة."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        # الاستدانة من مشهد جار اختيار صريح، فالاختبارات دي بتفتحه
        # مجلد بديل فاضي: الاختبارات دي عن الاستدانة من مشهد جار، ومش عايزينها
        # تتأثر بصور الاحتياطي الحقيقية في assets/pending_images (9202621).
        self.pending = os.path.join(self.tmp.name, "pending")
        os.makedirs(self.pending, exist_ok=True)
        self.cfg = {"ai_first": True, "image_fallback": "none", "image_reuse_wait": 0,
                    "allow_media_reuse": True, "pending_images_dir": self.pending}
        self.scene = {"image_prompt": "a desert", "search_query": "desert"}

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, i):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            kind = I.make_image(i, self.scene, work=self.work, cfg=self.cfg,
                                providers={"cf_image": lambda prompt, path: False})
        return kind, buf.getvalue()

    def test_reuse_is_off_by_default(self):
        self.cfg = {"ai_first": True, "image_fallback": "none", "image_reuse_wait": 0,
                    "pending_images_dir": self.pending}
        make_jpg(os.path.join(self.work, "0.jpg"), size=(1280, 720))
        with self.assertRaises(Exception):
            self._run(1)
        self.assertFalse(os.path.exists(os.path.join(self.work, "1.jpg")),
                         "ممنوع استدانة صورة مشهد تاني من غير ما الطلب يبان")

    def test_scene_without_media_reuses_the_previous_still(self):
        src = make_jpg(os.path.join(self.work, "0.jpg"), size=(1280, 720))
        with open(src, "rb") as f:
            before = f.read()
        kind, text = self._run(1)
        self.assertEqual(kind, "image")
        out = os.path.join(self.work, "1.jpg")
        self.assertTrue(os.path.exists(out))
        with open(out, "rb") as f:
            self.assertNotEqual(f.read(), before, "قص مختلف، مش نفس الصورة")
        self.assertIn("reusing the still from scene 1", text)

    def test_first_scene_reuses_forward(self):
        make_jpg(os.path.join(self.work, "1.jpg"), size=(1280, 720))
        kind, text = self._run(0)
        self.assertEqual(kind, "image")
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.jpg")))
        self.assertIn("reusing the still from scene 2", text)

    def test_no_media_at_all_still_stops(self):
        with self.assertRaises(Exception):
            self._run(0)

class ClimateRuleTests(unittest.TestCase):
    """قاعدة الثلج ثابتة في آخر البرومبت، وبتتفتح بس لما المشهد نفسه بارد."""

    def test_desert_scene_forbids_snow_in_the_hard_rules(self):
        p = I.prompt_for({"image_prompt": "a desert at noon"}, "STYLE")
        self.assertIn("no snow", p)
        self.assertIn("no polar scenery", p)
        self.assertTrue(p.endswith("no polar scenery"), "آخر حاجة في البرومبت")

    def test_a_cold_scene_keeps_the_option(self):
        p = I.prompt_for({"image_prompt": "a snowy forest", "narration": "في الشتاء"}, "STYLE")
        self.assertNotIn("no snow", p)

    def test_arabic_cold_word_counts_as_permission(self):
        self.assertTrue(I.mentions_cold({"narration": "ليلة باردة في الصحراء"}))
        self.assertFalse(I.mentions_cold({"narration": "الصحراء في الظهيرة"}))

    def test_the_climate_rule_survives_truncation(self):
        long_prompt = " ".join(["word"] * 80)
        with contextlib.redirect_stdout(io.StringIO()):
            p = I.prompt_for({"image_prompt": long_prompt}, "STYLE",
                             cfg={"image_prompt_max": 40})
        self.assertIn("no snow", p)
        self.assertIn("no faces", p)

    def test_the_anchor_no_longer_carries_the_snow_exception(self):
        from autovideo.media import providers as P
        out = P.build(cfg={}, work=tempfile.mkdtemp(), scenes=[], topic_en="Islamic history")
        self.assertIn("Islamic history", out["anchor"])
        self.assertNotIn("unless the narration", out["anchor"])
        self.assertNotIn("no snow", out["anchor"])


class PromptSimilarityTests(unittest.TestCase):
    """برومبتين متشابهين جدًا = صورة مكررة، والسطر بيقول كده."""

    def setUp(self):
        I._PROMPTS.clear()

    def test_near_identical_prompts_are_flagged(self):
        logs = []
        a = "desert dunes at sunset, documentary photograph, no snow"
        b = "desert dunes at sunset, documentary photograph, no snow, no faces"
        I.log_prompt(0, a, work="/tmp/w", log=logs.append)
        I.log_prompt(1, b, work="/tmp/w", log=logs.append)
        self.assertTrue(any("similar to scene 1" in m for m in logs), logs)
        self.assertTrue(any(m.startswith("IMAGE prompt scene 2:") for m in logs))

    def test_different_prompts_are_not_flagged(self):
        logs = []
        I.log_prompt(0, "a desert at noon", work="/tmp/w2", log=logs.append)
        I.log_prompt(1, "an old city gate at night", work="/tmp/w2", log=logs.append)
        self.assertFalse(any("similar" in m for m in logs), logs)
