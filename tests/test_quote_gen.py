#!/usr/bin/env python3
"""quotes/gen.py و quotes/auto.py: توليد الحكمة ونشرها."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.quotes import auto, gen


class Resp:
    def __init__(self, text, code=200):
        self._t = text
        self.status_code = code
        self.ok = code == 200
    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError("HTTP %s" % self.status_code)
    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._t}]}}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.used = os.path.join(self.tmp.name, "quotes_used.json")
        self.backup = os.path.join(self.tmp.name, "quotes_backup.json")


class RawTests(Base):
    def test_plain_text_is_cleaned(self):
        h = mock.Mock()
        h.post.return_value = Resp('  «الصبر مفتاح الفرج»  ')
        self.assertEqual(gen._quote_raw("x", {"gemini_key": "k"}, h), "الصبر مفتاح الفرج")

    def test_json_wrapped_answer_is_unwrapped(self):
        h = mock.Mock()
        h.post.return_value = Resp('{"quote": "من جد وجد"}')
        self.assertEqual(gen._quote_raw("x", {"gemini_key": "k"}, h), "من جد وجد")

    def test_short_answer_rejected_then_fallback(self):
        h = mock.Mock()
        h.post.return_value = Resp("لا")
        self.assertEqual(gen._quote_raw("x", {"gemini_key": "k"}, h), gen.FIXED_QUOTE)

    def test_second_model_is_tried(self):
        h = mock.Mock()
        h.post.side_effect = [Resp("", code=500), Resp("حكمة تانية جميلة")]
        cfg = {"gemini_key": "k", "gemini_model": "m1", "gemini_fallbacks": ["m2"]}
        self.assertEqual(gen._quote_raw("x", cfg, h), "حكمة تانية جميلة")


class GetQuoteTests(Base):
    def test_new_quote_is_recorded(self):
        with mock.patch.object(gen, "_quote_raw", lambda t=None, cfg=None, http=None: "حكمة جديدة"):
            q = gen._get_quote("الحياة", used_path=self.used, backup_path=self.backup)
        self.assertEqual(q, "حكمة جديدة")
        self.assertEqual(json.load(open(self.used)), ["حكمة جديدة"])

    def test_repeat_is_rejected_and_retried(self):
        Path(self.used).write_text(json.dumps(["حكمة جديدة"]), encoding="utf-8")
        answers = iter(["حكمة جديدة", "حكمة تانية"])
        with mock.patch.object(gen, "_quote_raw", lambda t=None, cfg=None, http=None: next(answers)):
            q = gen._get_quote("الحياة", used_path=self.used, backup_path=self.backup)
        self.assertEqual(q, "حكمة تانية")

    def test_falls_back_to_backup_list(self):
        Path(self.backup).write_text(json.dumps(["حكمة احتياطية"]), encoding="utf-8")
        with mock.patch.object(gen, "_quote_raw", lambda t=None, cfg=None, http=None: gen.FIXED_QUOTE):
            q = gen._get_quote("الحياة", used_path=self.used, backup_path=self.backup)
        self.assertEqual(q, "احتياطية" in q and q or "حكمة احتياطية")

    def test_no_backup_gives_the_fixed_quote(self):
        with mock.patch.object(gen, "_quote_raw", lambda t=None, cfg=None, http=None: gen.FIXED_QUOTE):
            q = gen._get_quote("الحياة", used_path=self.used, backup_path=self.backup)
        self.assertEqual(q, gen.FIXED_QUOTE)

    def test_qnorm_ignores_diacritics_and_punctuation(self):
        self.assertEqual(gen._qnorm("الحِكْمَةُ، نور!"), gen._qnorm("الحكمة نور"))


class AutoTests(Base):
    def setUp(self):
        super().setUp()
        self.img = os.path.join(self.tmp.name, "quote_1.jpg")
        self.hist = os.path.join(self.tmp.name, "history.json")
        self.lock = os.path.join(self.tmp.name, ".quote_lock")

    def _run(self, cfg, draw_ok=True, fb=None, ig=None):
        def make_image(quote, out):
            Path(out).write_bytes(b"jpg")
            return out
        with mock.patch.object(gen, "_get_quote", lambda *a, **k: "حكمة اليوم"), \
             mock.patch.object(gen, "make_image", make_image if draw_ok else mock.Mock(side_effect=RuntimeError("draw"))), \
             mock.patch.object(auto.brand, "stamp", lambda p: p), \
             mock.patch.object(auto.facebook, "upload_facebook_photo", fb or (lambda *a, **k: "fb1")), \
             mock.patch.object(auto.instagram, "upload_instagram_photo", ig or (lambda *a, **k: "ig1")), \
             mock.patch.object(auto.notify, "notify", lambda *a, **k: True):
            return auto.main(cfg=cfg, http=object(), now=1700000000.0,
                             hist_path=self.hist, work_dir=self.tmp.name,
                             lock_path=self.lock)

    def test_success_records_history(self):
        rc = self._run({"upload_facebook": True, "upload_instagram": True})
        self.assertEqual(rc, 0)
        rec = json.load(open(self.hist))[-1]
        self.assertEqual(rec["type"], "quote")
        self.assertEqual(rec["fb"], "ok")
        self.assertEqual(rec["want"], {"fb": True, "ig": True})
        self.assertIn("حكمة: حكمة اليوم", rec["title"])

    def test_nothing_enabled_just_saves(self):
        rc = self._run({})
        self.assertEqual(rc, 0)
        rec = json.load(open(self.hist))[-1]
        self.assertIsNone(rec["fb"])
        self.assertIsNone(rec["ig"])

    def test_failed_platform_returns_one(self):
        rc = self._run({"upload_facebook": True}, fb=lambda *a, **k: None)
        self.assertEqual(rc, 1)

    def test_draw_failure_returns_one_without_history(self):
        rc = self._run({"upload_facebook": True}, draw_ok=False)
        self.assertEqual(rc, 1)
        self.assertFalse(os.path.exists(self.hist))


if __name__ == "__main__":
    unittest.main(verbosity=2)
