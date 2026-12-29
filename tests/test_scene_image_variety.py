#!/usr/bin/env python3
"""تنويع صور المشاهد: مفيش صورتين متطابقتين في نفس الفيديو.

تشغيل 144 طلع بـ«5 scenes use cropped fallback images»: Cloudflare وقع،
Pollinations محصور، والكود القديم كان بينسخ صورة المشهد اللي قبله بالبايت —
فنفس الصورة بتظهر كذا مرة. الاختبارات دي بتشغّل `make_image` بمزودين وهميين
وبتقيس الملفات نفسها على القرص، مش سجل في الذاكرة.
"""
import contextlib
import hashlib
import io
import os
import random
import shutil
import tempfile
import unittest

import helpers  # noqa: F401

from PIL import Image, ImageDraw

from autovideo.media import images as I
from autovideo.media import scene_variety
from autovideo.pipeline import verify

CFG = {"ai_first": True, "image_fallback": "none", "video_res": "1280x720",
       "image_reuse_wait": 0}


def detailed(path, tone, size=(1024, 576)):
    """صورة بتفاصيل مختلفة حسب tone: أشكال عشوائية ثابتة البذرة.

    البصمة الإدراكية بتقرا التركيب (أسود/أبيض)، فصورتين بنفس الخطوط وألوان
    مختلفة بتتحسب نفس اللقطة — وده صح: المشاهد بتتشابه بالشكل مش باللون.
    """
    rnd = random.Random(sum(int(c) for c in tone))
    im = Image.new("RGB", size, tone)
    d = ImageDraw.Draw(im)
    for _ in range(40):
        x0 = rnd.randrange(0, size[0] - 1)
        y0 = rnd.randrange(0, size[1] - 1)
        d.rectangle([x0, y0, x0 + rnd.randrange(30, 300), y0 + rnd.randrange(30, 200)],
                    fill=(rnd.randrange(0, 256), rnd.randrange(0, 256), rnd.randrange(0, 256)))
    im.save(path, format="JPEG", quality=90)
    return path


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name
        self.pending = os.path.join(self.work, "pending")
        os.makedirs(self.pending, exist_ok=True)
        self.cfg = dict(CFG, pending_images_dir=self.pending)
        self.scenes = []
        self.out = io.StringIO()

    def tearDown(self):
        self.tmp.cleanup()

    def _scene(self, i, prompt=None):
        sc = {"image_prompt": prompt or "a stone palace wall", "search_query": "stone wall"}
        self.scenes.append(sc)
        return sc

    def _run(self, i, providers, cfg=None):
        with contextlib.redirect_stdout(self.out):
            return I.make_image(i, self.scenes[i], work=self.work,
                                cfg=cfg or self.cfg, providers=providers)


class TwentySceneTests(Base):
    """٢٠ مشهد: المزود بيرجّع صورة واحدة مكررة في المحاولة الأولى لكل مشهد."""

    def test_twenty_scenes_have_no_two_identical_images(self):
        # المزود «عالق»: بيرجّع نفس الصورة اللي قبلها في كل محاولة تالتة،
        # زي ما الموديلات المجانية بتعمل لما البرومبت يتكرر.
        state = {"n": 0, "last": None}

        def cf(prompt, path):
            state["n"] += 1
            if state["n"] % 3 != 2 or state["last"] is None:
                n = state["n"]
                detailed(path, (40 + (n * 17) % 200, 60 + (n * 29) % 150,
                                80 + (n * 41) % 120))
                with open(path, "rb") as f:
                    state["last"] = f.read()
            else:
                with open(path, "wb") as f:
                    f.write(state["last"])        # نفس الصورة اللي قبلها
            return True

        for i in range(20):
            self._scene(i, "a stone palace wall")
        kinds = [self._run(i, {"cf_image": cf}) for i in range(20)]

        self.assertEqual(set(kinds), {"image"})
        files = [os.path.join(self.work, "%d.jpg" % i) for i in range(20)]
        self.assertTrue(all(os.path.isfile(p) for p in files), "كل مشهد له صورة")
        hashes = [sha(p) for p in files]
        self.assertEqual(len(set(hashes)), 20,
                         "صورتين متطابقتين في نفس الفيديو: %r" % hashes)
        self.assertIn("IMAGE variety scene 2:", self.out.getvalue(),
                      "التكرار لازم يبان في اللوج بالسبب")

    def test_a_stuck_provider_never_copies_a_neighbour(self):
        # المزود بيرجّع نفس الصورة دايمًا: المشهد ياخد صورة مختلفة (تدرّج) أو
        # ماياخدش حاجة، ومستحيل ياخد نسخة من صورة مشهد تاني.
        same = detailed(os.path.join(self.work, "one.jpg"), (90, 110, 130))

        def cf(prompt, path):
            shutil.copyfile(same, path)
            return True

        for i in range(3):
            self._scene(i)
        self._run(0, {"cf_image": cf})
        for i in (1, 2):
            self._run(i, {"cf_image": cf})
        files = [os.path.join(self.work, "%d.jpg" % i) for i in range(3)]
        hashes = [sha(p) for p in files if os.path.isfile(p)]
        self.assertEqual(len(hashes), len(set(hashes)),
                         "مفيش صورتين متطابقتين حتى لما المزود عالق")
        self.assertEqual(self.scenes[1].get("image_source"), "backdrop")


class PollinationsCopyTests(Base):
    """الصورة البديلة اللي بترجع نفسها: ممنوع نسخ ملف مشهد تاني زي ما هو."""

    def test_crop_mode_never_copies_the_previous_frame(self):
        img = detailed(os.path.join(self.work, "poll.jpg"), (60, 80, 100))
        with open(img, "rb") as f:
            payload = f.read()

        class Resp:
            status_code = 200
            ok = True

            def __init__(self, content):
                self.content = content

        class Fake:
            def get(self, url, timeout=None):
                return Resp(payload)

        cfg = dict(self.cfg, image_fallback="crop", image_fallback_retries=1,
                   image_retry_sleep=0)
        orig = (I.requests, I.time.sleep)
        I.requests = Fake()
        I.time.sleep = lambda s: None
        try:
            for i in range(3):
                self._scene(i)
                self._run(i, {"cf_image": None}, cfg)
        finally:
            I.requests, I.time.sleep = orig
        files = [os.path.join(self.work, "%d.jpg" % i) for i in range(3)]
        hashes = [sha(p) for p in files if os.path.isfile(p)]
        self.assertEqual(len(hashes), len(set(hashes)),
                         "مفيش نسخة حرفية من صورة مشهد تاني")
        self.assertEqual(self.scenes[1].get("image_source"), "backdrop")


class PromptVarietyTests(Base):
    def test_a_repeated_prompt_gets_a_different_angle(self):
        prompts = []

        def cf(prompt, path):
            prompts.append(prompt)
            detailed(path, (50 + len(prompts) * 37, 70 + len(prompts) * 11, 90))
            return True

        for i in range(2):
            self._scene(i, "a stone palace wall under a clear sky")
        self._run(0, {"cf_image": cf})
        self._run(1, {"cf_image": cf})
        self.assertNotEqual(prompts[0], prompts[1],
                            "نفس البرومبت = نفس الصورة، فلازم يتغير")
        self.assertIn("IMAGE variety scene 2:", self.out.getvalue())


class VerifyImagesTests(Base):
    def test_identical_frames_warn_but_do_not_stop_the_publish(self):
        # قاعدة عبود: النشر ميتوقفش. التكرار البصري تحذير، مش فشل.
        detailed(os.path.join(self.work, "0.jpg"), (60, 80, 100))
        shutil.copyfile(os.path.join(self.work, "0.jpg"),
                        os.path.join(self.work, "1.jpg"))
        job = {"scenes": [{"image_source": "pollinations"},
                          {"image_source": "pollinations"}]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = verify.check_scene_images(job, self.work, self.cfg)
        out = buf.getvalue()
        self.assertTrue(ok, "التكرار مايوقفش النشر افتراضيًا")
        self.assertIn("same picture", out)
        self.assertIn("WARN", out)
        self.assertNotIn("FAIL", out)

    def test_the_check_can_be_made_a_failure(self):
        detailed(os.path.join(self.work, "0.jpg"), (60, 80, 100))
        shutil.copyfile(os.path.join(self.work, "0.jpg"),
                        os.path.join(self.work, "1.jpg"))
        job = {"scenes": [{}, {}]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = verify.check_scene_images(
                job, self.work, dict(self.cfg, image_duplicate_fail=True))
        self.assertFalse(ok)
        self.assertIn("FAIL", buf.getvalue())

    def test_different_frames_pass_and_report_the_sources(self):
        detailed(os.path.join(self.work, "0.jpg"), (60, 80, 100))
        detailed(os.path.join(self.work, "1.jpg"), (180, 120, 60))
        job = {"scenes": [{"image_source": "cloudflare"},
                          {"fallback_image": "crop"}]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = verify.check_scene_images(job, self.work, self.cfg)
        out = buf.getvalue()
        self.assertTrue(ok)
        self.assertIn("cloudflare=1", out)
        self.assertIn("pollinations=1", out)
        self.assertIn("no two the same", out)


class WorstCaseTests(Base):
    """كل المزوّدين واقعين: المشهد لازم يطلع بصورة، والفيديو ينشر."""

    def test_a_scene_always_gets_an_image_even_when_every_provider_is_down(self):
        cfg = dict(self.cfg, image_fallback="none", image_stock_fallback=False)
        kinds = []
        for i in range(3):
            self._scene(i)
            kinds.append(self._run(i, {"cf_image": lambda p, x: False}, cfg))
        self.assertEqual(kinds, ["image", "image", "image"])
        files = [os.path.join(self.work, "%d.jpg" % i) for i in range(3)]
        self.assertTrue(all(os.path.isfile(p) for p in files))
        self.assertEqual(self.scenes[0].get("image_source"), "backdrop")
        hashes = [sha(p) for p in files]
        self.assertEqual(len(set(hashes)), 3, "التدرّج بيتغير من مشهد للتاني")
        self.assertIn("plain backdrop", self.out.getvalue())


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_same_file_is_rejected_for_another_scene(self):
        p = detailed(os.path.join(self.work, "a.jpg"), (50, 60, 70))
        q = os.path.join(self.work, "b.jpg")
        shutil.copyfile(p, q)
        scene_variety.register(0, p, self.work)
        self.assertIn("identical", scene_variety.check(1, q, self.work, {}))
        self.assertIsNone(scene_variety.check(0, q, self.work, {}),
                          "نفس المشهد يقدر يعيد تسجيل صورته")

    def test_a_recoded_copy_is_still_caught(self):
        p = detailed(os.path.join(self.work, "a.jpg"), (50, 60, 70))
        q = os.path.join(self.work, "b.jpg")
        with Image.open(p) as im:
            im.save(q, format="JPEG", quality=70)     # نفس الصورة، ملف تاني
        scene_variety.register(0, p, self.work)
        self.assertIsNotNone(scene_variety.check(1, q, self.work, {}),
                             "البصمة الإدراكية بتلقط نفس الصورة بعد إعادة الترميز")

    def test_the_check_can_be_switched_off(self):
        p = detailed(os.path.join(self.work, "a.jpg"), (50, 60, 70))
        q = os.path.join(self.work, "b.jpg")
        shutil.copyfile(p, q)
        scene_variety.register(0, p, self.work)
        self.assertIsNone(scene_variety.check(1, q, self.work,
                                              {"image_duplicate_check": False}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
