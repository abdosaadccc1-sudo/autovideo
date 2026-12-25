#!/usr/bin/env python3
"""media/quran_font.py: خط القرآن المثبّت، وسطر اللوج، وفحص المربعات الفاضية."""
import io
import os
import tempfile
import unittest
import zipfile
from unittest import mock

from helpers import ROOT  # noqa: F401

from autovideo.media import quran_font

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _zip_with(data, member=quran_font.AMIRI_QURAN_MEMBER):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(member, data)
    return buf.getvalue()


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, True))

    def test_a_missing_font_is_reported_as_missing(self):
        ok, why = quran_font.verify(os.path.join(self.dir, "nope.ttf"))
        self.assertFalse(ok)
        self.assertEqual(why, "missing")

    def test_a_file_with_the_wrong_size_is_rejected_before_hashing(self):
        path = os.path.join(self.dir, "small.ttf")
        with open(path, "wb") as fh:
            fh.write(b"x" * 10)
        ok, why = quran_font.verify(path)
        self.assertFalse(ok)
        self.assertIn("size", why)


class EnsureTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, True))

    def test_a_failed_download_stops_the_render(self):
        def boom(url):
            raise OSError("no network")
        with self.assertRaises(SystemExit) as ctx:
            quran_font.ensure(base=self.dir, opener=boom, log=lambda *a, **k: None)
        self.assertIn("refusing to render", str(ctx.exception))

    def test_a_download_that_fails_the_hash_stops_the_render(self):
        with mock.patch.object(quran_font, "AMIRI_QURAN_BYTES", 4), \
             mock.patch.object(quran_font, "AMIRI_QURAN_SHA256", "0" * 64):
            with self.assertRaises(SystemExit) as ctx:
                quran_font.ensure(base=self.dir,
                                  opener=lambda url: _zip_with(b"abcd"),
                                  log=lambda *a, **k: None)
        self.assertIn("failed verification", str(ctx.exception))

    def test_a_verified_download_is_used(self):
        import hashlib
        data = b"fontbytes"
        sha = hashlib.sha256(data).hexdigest()
        with mock.patch.object(quran_font, "AMIRI_QURAN_BYTES", len(data)), \
             mock.patch.object(quran_font, "AMIRI_QURAN_SHA256", sha):
            path = quran_font.ensure(base=self.dir,
                                     opener=lambda url: _zip_with(data),
                                     log=lambda *a, **k: None)
        self.assertTrue(os.path.exists(path))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), data)


class GlyphTests(unittest.TestCase):
    """الفحص نفسه: حرف مش موجود في الخط = مربع فاضي = البناء يقف."""

    def test_the_mark_ranges_are_the_ones_that_matter(self):
        cps = set()
        for a, b in quran_font.QURAN_MARK_RANGES:
            cps.update(range(a, b + 1))
        self.assertIn(0x0670, cps)      # الألف الخنجرية
        self.assertIn(0x06E1, cps)      # السكون المصحفي
        self.assertIn(0x06D6, cps)      # بداية علامات الوقف

    @unittest.skipUnless(os.path.exists(DEJAVU), "no system font to test against")
    def test_a_font_without_the_marks_is_caught(self):
        missing = quran_font.missing_glyphs(DEJAVU, "\u4e00\u06e1")
        self.assertTrue(missing, "خط لاتيني لازم يبان ناقص العلامات دي")

    @unittest.skipUnless(os.path.exists(DEJAVU), "no system font to test against")
    def test_check_text_raises_on_a_missing_glyph(self):
        with self.assertRaises(SystemExit):
            quran_font.check_text(DEJAVU, "\u4e00", log=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
