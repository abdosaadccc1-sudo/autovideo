#!/usr/bin/env python3
"""adhkar/reel.py و reel_video.py: رسم الصورة وتجميع الريل."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.adhkar import reel, reel_video

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEJAVU_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
DATA = [{"category": "أذكار الصباح", "audio": "/a.mp3",
         "array": [{"id": 1, "text": "سبحان الله وبحمده", "count": 3},
                   {"id": 2, "text": "لا إله إلا الله"}]},
        {"category": "أذكار النوم", "audio": "", "array": [{"id": 3, "text": "ذكر"}]},
        {"category": "بدون تسجيل", "audio": "", "array": [{"id": 4, "text": "ذكر"}]}]


def _fonts(d):
    os.makedirs(d, exist_ok=True)
    for name, src in (("Amiri-Regular.ttf", DEJAVU), ("Amiri-Bold.ttf", DEJAVU_B),
                      ("Cairo-Regular.ttf", DEJAVU), ("Amiri-Bold.ttf", DEJAVU_B)):
        if os.path.exists(src):
            Path(os.path.join(d, name)).write_bytes(Path(src).read_bytes())
    return d


class WrapTests(unittest.TestCase):
    def test_wrap_text_counts_chars(self):
        out = reel.wrap_text_for_image("سبحان الله وبحمده سبحان الله العظيم", max_chars=20)
        for line in out.split("\n"):
            self.assertLessEqual(len(line), 22)
        self.assertIn("سبحان", out)

    def test_wrap_text_keeps_all_words(self):
        text = "أ ب ج د هـ و ز"
        out = reel.wrap_text_for_image(text, max_chars=3).split("\n")
        self.assertEqual(" ".join(out).split(), text.split())


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bg = os.path.join(self.tmp.name, "bg.jpg")
        self.fonts = _fonts(os.path.join(self.tmp.name, "fonts"))
        from PIL import Image
        Image.new("RGB", (720, 1280), (40, 90, 60)).save(self.bg)
        self.stamped = []

    def tearDown(self):
        self.tmp.cleanup()

    def _make(self, **kw):
        out = os.path.join(self.tmp.name, "out.png")
        kw.setdefault("bg_fn", lambda: (self.bg, None))
        kw.setdefault("fonts_dir", self.fonts)
        kw.setdefault("stamp_fn", lambda p: self.stamped.append(p))
        lines, size = reel.make_image("أذكار الصباح", "سبحان الله وبحمده", 3, out, **kw)
        return out, lines, size

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_makes_image_and_stamps(self):
        out, lines, size = self._make()
        self.assertTrue(os.path.getsize(out) > 1000)
        self.assertGreaterEqual(lines, 1)
        self.assertEqual(self.stamped, [out])

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_no_background_raises(self):
        with self.assertRaises(RuntimeError):
            reel.make_image("x", "y", 1, os.path.join(self.tmp.name, "o.png"),
                            bg_fn=lambda: (None, None), fonts_dir=self.fonts,
                            stamp_fn=lambda p: None, base_dir=self.tmp.name,
                            style={"night": False})

    def test_style_merges_defaults(self):
        s = dict(reel.DEFAULT_STYLE)
        s.update({"color": "#ffffff", "pos": "top"})
        self.assertEqual(s["box"], True)
        self.assertEqual(s["pos"], "top")


class BuildReelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = os.path.join(self.tmp.name, "adhkar_raw_1.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self.audio = os.path.join(self.tmp.name, "custom_audio.mp3")
        Path(self.audio).write_bytes(b"ID3fake")

    def tearDown(self):
        self.tmp.cleanup()

    def _runner(self, cmd, **kw):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="12.5\n", stderr="")
        Path(cmd[-1]).write_bytes(b"x" * 20000)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def test_category_one_uses_custom_audio(self):
        def image_fn(category, text, count, path):
            Path(path).write_bytes(b"img")
            return 2, 55
        r = reel_video.build_reel(1, raw_path=self.raw, outdir=os.path.join(self.tmp.name, "out"),
                                  work_dir=os.path.join(self.tmp.name, "work"),
                                  audio_default=self.audio, runner=self._runner,
                                  stamp_time=__import__("datetime").datetime(2026, 12, 17, 18, 0, 0),
                                  image_fn=image_fn, choose=lambda xs: xs[0])
        self.assertEqual(r["audio_source"], "custom")
        self.assertEqual(r["audio_duration"], 12.5)
        self.assertTrue(r["video"].endswith("adhkar_20261217_180000.mp4"))
        self.assertTrue(os.path.exists(r["image"]))

    def test_other_category_downloads_category_audio(self):
        fetched = {}

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ID3" + b"\x00" * 30000

        def opener(url):
            fetched["url"] = url
            return FakeResp()

        def image_fn(category, text, count, path):
            Path(path).write_bytes(b"img")
            return 1, 60
        r = reel_video.build_reel(0, dhikr_id=1, raw_path=self.raw,
                                  outdir=os.path.join(self.tmp.name, "out"),
                                  work_dir=os.path.join(self.tmp.name, "work"),
                                  runner=self._runner, opener=opener,
                                  image_fn=image_fn)
        self.assertEqual(r["audio_source"], "category")
        self.assertIn("/a.mp3", fetched["url"])

    def test_category_one_falls_back_when_the_local_file_is_missing(self):
        # custom_audio.mp3 مش في الريبو: كان التصنيف 1 بيفشل على runner
        fetched = {}

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ID3" + b"\x00" * 30000

        def opener(url):
            fetched["url"] = url
            return FakeResp()

        def image_fn(category, text, count, path):
            Path(path).write_bytes(b"img")
            return 2, 55
        missing = os.path.join(self.tmp.name, "no-such-custom.mp3")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            r = reel_video.build_reel(1, dhikr_id=3, raw_path=self.raw,
                                      outdir=os.path.join(self.tmp.name, "out"),
                                      work_dir=os.path.join(self.tmp.name, "work"),
                                      audio_default=missing, runner=self._runner,
                                      opener=opener, image_fn=image_fn,
                                      choose=lambda xs: xs[0])
        self.assertNotEqual(r["audio_source"], "custom")
        self.assertIn("/main", fetched["url"])
        self.assertIn("custom_audio.mp3 not found - using the fetched recording", buf.getvalue())
        self.assertIn("cat 1 dhikr 3", buf.getvalue())

    def test_unknown_dhikr_raises(self):
        with self.assertRaises(ValueError):
            reel_video.build_reel(0, dhikr_id=99, raw_path=self.raw)

    def test_category_without_audio_raises(self):
        with self.assertRaises(ValueError):
            reel_video.build_reel(2, raw_path=self.raw,
                                  outdir=os.path.join(self.tmp.name, "out"),
                                  work_dir=os.path.join(self.tmp.name, "work"))


class DesignTests(unittest.TestCase):
    def test_approved_design_defaults(self):
        self.assertTrue(reel.DEFAULT_STYLE["night"])
        self.assertTrue(reel.DEFAULT_STYLE["box"])
        self.assertEqual(reel.DEFAULT_STYLE["color"], "#ffffff")
        self.assertIn("وَاذْكُر رَّبَّكَ", reel.VERSE)
        self.assertEqual(reel.VERSE_REF, "الأعراف 205")

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_night_fallback_and_old_name_guard(self):
        with tempfile.TemporaryDirectory() as d:
            fonts = _fonts(os.path.join(d, "fonts"))
            out = os.path.join(d, "o.png")
            lines, size = reel.make_image(
                "أذكار النوم", "اللهم أسلمت نفسي إليك", 1, out,
                bg_fn=lambda: (None, None), fonts_dir=fonts,
                stamp_fn=lambda p: None, base_dir=d)
            self.assertTrue(os.path.getsize(out) > 1000)
            with self.assertRaises(ValueError):
                reel.make_image("تعلم واكتشف", "ذكر", 1, out,
                                bg_fn=lambda: (None, None), fonts_dir=fonts,
                                stamp_fn=lambda p: None, base_dir=d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
