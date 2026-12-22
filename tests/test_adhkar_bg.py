#!/usr/bin/env python3
"""adhkar/bg.py: خلفيات الأذكار واختيارها."""
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.adhkar import bg


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self._orig = (bg.BG, bg.SF, bg.CF)
        bg.BG = os.path.join(d, "adhkar_bgs")
        bg.SF = os.path.join(bg.BG, "styles.json")
        bg.CF = os.path.join(bg.BG, "active.json")
        os.makedirs(bg.BG, exist_ok=True)

    def tearDown(self):
        bg.BG, bg.SF, bg.CF = self._orig
        self.tmp.cleanup()


class PickTests(Base):
    def test_empty_folder(self):
        self.assertEqual(bg.pick_for_reel(), (None, None))

    def test_uses_selected_background_with_its_style(self):
        Path(os.path.join(bg.BG, "a.jpg")).write_bytes(b"x")
        Path(os.path.join(bg.BG, "b.jpg")).write_bytes(b"x")
        bg.Q._wj(bg.SF, {"b.jpg": {"size": 60}})
        bg.Q._wj(bg.CF, {"sel": "b.jpg", "random": False})
        path, style = bg.pick_for_reel()
        self.assertTrue(path.endswith("b.jpg"))
        self.assertEqual(style, {"size": 60})

    def test_random_ignores_selection(self):
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            Path(os.path.join(bg.BG, n)).write_bytes(b"x")
        bg.Q._wj(bg.CF, {"sel": "a.jpg", "random": True})
        seen = {bg.pick_for_reel()[0].split("/")[-1] for _ in range(30)}
        self.assertGreater(len(seen), 1)

    def test_selection_of_missing_file_falls_back(self):
        Path(os.path.join(bg.BG, "a.jpg")).write_bytes(b"x")
        bg.Q._wj(bg.CF, {"sel": "gone.jpg", "random": False})
        self.assertTrue(bg.pick_for_reel()[0].endswith("a.jpg"))

    def test_gen_makes_plain_pngs(self):
        n = bg.gen()
        self.assertEqual(n, len(bg.Q.PAL))
        self.assertEqual(len(bg.list_bgs()), len(bg.Q.PAL))
        self.assertEqual(bg.gen(), 0)


class HandlerTests(Base):
    class H:
        def __init__(self, path, body=None):
            self.path = path
            self.body = body
            self.sent = None
            self.code = None
        def send_json(self, obj, code=200):
            self.sent, self.code = obj, code
            return obj
        def send_bytes(self, data, ctype):
            self.sent = data
            return data
        def read_body(self):
            return self.body

    def test_list(self):
        h = self.H("/api/ab/list")
        self.assertIn("active", bg.handle(h, "GET"))

    def test_upload_then_delete(self):
        data = "data:image/png;base64," + base64.b64encode(b"png").decode()
        h = self.H("/api/ab/upload", {"data": data})
        name = bg.handle(h, "POST")["name"]
        self.assertIn(name, bg.list_bgs())
        h2 = self.H("/api/ab/del", {"n": name})
        bg.handle(h2, "POST")
        self.assertNotIn(name, bg.list_bgs())

    def test_active_route_persists(self):
        Path(os.path.join(bg.BG, "a.jpg")).write_bytes(b"x")
        h = self.H("/api/ab/active", {"sel": "a.jpg", "random": False})
        bg.handle(h, "POST")
        self.assertEqual(bg.get_active(), {"sel": "a.jpg", "random": False})

    def test_unknown(self):
        h = self.H("/api/ab/nope")
        bg.handle(h, "GET")
        self.assertEqual(h.code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
