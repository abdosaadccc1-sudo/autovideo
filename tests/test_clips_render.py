#!/usr/bin/env python3
"""تنفيذ المقطع فعليًا: 1080×1920، مقصوص مش بحواف، وطوله زي الخطة.

الاختبار ده بيحتاج ffmpeg، وبيتخطى لوحده لو مش موجود. مابيتحققش من شكل
الترجمة (محتاج خط عربي على الجهاز) - بيتحقق من الهندسة والمدة، لأنهم دول
اللي بيفضلوا غلط من غير ما حد ياخد باله.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.clips.config import from_config
from autovideo.clips.render import filter_chain, render_clip
from autovideo.clips.select import ClipPlan, Cue

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                   "-show_entries", "stream=width,height",
                                   "-of", "csv=p=0", path]).decode().strip()
    w, h = out.split(",")[:2]
    return int(w), int(h)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "final.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=12",
                        "-f", "lavfi", "-i", "sine=frequency=200:duration=12",
                        "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", self.src], check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plan(self, start=1.0, end=11.0):
        cues = (Cue(start, start + 3, "جملة أولى كاملة.", 0),
                Cue(start + 3, end, "وجملة تانية كاملة.", 0))
        return ClipPlan(start=start, end=end, hook="جملة أولى كاملة.",
                        text="جملة أولى كاملة. وجملة تانية كاملة.",
                        scene_span=(0, 0), score=1.0, reasons=("test",),
                        cues=cues)

    def test_a_clip_comes_out_vertical_and_as_long_as_planned(self):
        cc = from_config({})
        out = render_clip(self._plan(), self.src, self.tmp, cc, 1)
        self.assertEqual(_probe(out), (1080, 1920))
        got = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", out]).decode().strip())
        self.assertAlmostEqual(got, 10.0, delta=0.6)

    def test_the_filter_chain_crops_instead_of_letterboxing(self):
        cc = from_config({})
        chain = filter_chain(cc, None, None, None)
        self.assertIn("force_original_aspect_ratio=increase", chain)
        self.assertIn("crop=1080:1920", chain)
        self.assertNotIn("pad=", chain, "الحواف السودة ممنوعة: الإطار بيتقص")

    def test_the_old_caption_band_is_cut_off_by_default(self):
        cc = from_config({})
        self.assertTrue(any(p.startswith("crop=iw:trunc(ih")
                            for p in filter_chain(cc, None, None, None).split(",")))
        cc2 = from_config({"clip_crop_bottom_pct": 0})
        self.assertFalse(any(p.startswith("crop=iw:trunc(ih")
                             for p in filter_chain(cc2, None, None, None).split(",")))


if __name__ == "__main__":
    unittest.main()
