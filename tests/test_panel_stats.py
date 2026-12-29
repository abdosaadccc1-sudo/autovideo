#!/usr/bin/env python3
"""panel/stats.py: الإحصائيات والتحذيرات (بدون شبكة)."""
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import config
from autovideo.panel import stats
import stats_lib


def post(**kw):
    d = {"id": "", "title": "", "t": None, "views": None, "likes": 0,
         "comments": 0, "shares": 0, "url": "", "status": ""}
    d.update(kw)
    return d


class AnalyzeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (stats.CACHE, stats.SCFG, stats.LOGF)
        stats.CACHE = os.path.join(self.tmp.name, "stats_cache.json")
        stats.SCFG = os.path.join(self.tmp.name, "stats_cfg.json")
        stats.LOGF = os.path.join(self.tmp.name, "smart.log")
        # stats.py reads config.CFG at runtime, so privacy from config.json leaks in.
        self._orig_cfg = config.CFG
        config.CFG = dict(self._orig_cfg, privacy="public")

    def tearDown(self):
        config.CFG = self._orig_cfg
        (stats.CACHE, stats.SCFG, stats.LOGF) = self._orig
        self.tmp.cleanup()

    def test_automatic_repairs_are_disabled_by_default(self):
        self.assertFalse(stats.scfg()["auto_fix"])

    def test_failed_platform_is_a_warning(self):
        w = stats.analyze({"ig": {"ok": False, "error": "توكن"}})
        self.assertEqual(w[0]["level"], "bad")
        self.assertIn("إنستجرام", w[0]["msg"])

    def test_old_posts_with_no_views_is_bad(self):
        old = "2020-01-01T10:00:00+00:00"
        d = {"yt": {"ok": True, "posts": [post(t=old, views=0) for _ in range(4)]}}
        w = stats.analyze(d)
        self.assertTrue(any(x["level"] == "bad" and "بدون أي مشاهدة" in x["msg"] for x in w))

    def test_private_youtube_video_gets_a_fix(self):
        d = {"yt": {"ok": True, "posts": [post(t="2020-01-01T10:00:00+00:00", views=5,
                                               status="private|uploaded", id="v1")]}}
        w = stats.analyze(d)
        fix = [x for x in w if x.get("fix")]
        self.assertTrue(fix)
        self.assertEqual(fix[0]["fix"]["act"], "yt_public")
        self.assertEqual(fix[0]["fix"]["id"], "v1")

    def test_instagram_quota_warning(self):
        d = {"ig": {"ok": True, "posts": [], "quota": 90}}
        w = stats.analyze(d)
        self.assertTrue(any("حد النشر" in x["msg"] for x in w))

    def test_best_hours_needs_two_posts_per_hour(self):
        d = {"yt": {"ok": True, "posts": [
            post(t="2026-12-10T09:00:00+00:00", views=100),
            post(t="2026-12-11T09:00:00+00:00", views=200),
            post(t="2026-12-12T09:00:00+00:00", views=150)]}}
        best = stats.best_hours(d)
        local_hour = stats.iso("2026-12-10T09:00:00+00:00").hour
        self.assertEqual(best[0]["hour"], local_hour)
        self.assertEqual(best[0]["n"], 3)

    def test_hours_ago_parses_zulu(self):
        self.assertIsNotNone(stats.hours_ago("2026-12-17T10:00:00Z"))

    def test_bad_time_gives_none(self):
        self.assertIsNone(stats.hours_ago("not a date"))

    def test_page_and_badge(self):
        class H:
            path = "/stats"
            def send_bytes(self, data, ctype):
                self.data = data
                return data
            def send_json(self, obj, code=200):
                self.obj = obj
                return obj
            def read_body(self):
                return {}
        h = H()
        stats.handle(h, "GET")
        self.assertIn("الإحصائيات", h.data.decode("utf-8"))
        h2 = H()
        h2.path = "/api/st/badge"
        Path(stats.CACHE).write_text(json.dumps({"warnings": [1, 2]}), encoding="utf-8")
        stats.handle(h2, "GET")
        self.assertEqual(h2.obj, {"n": 2})

    def test_cfg_route_saves(self):
        class H:
            path = "/api/st/cfg"
            def send_json(self, obj, code=200):
                self.obj = obj
                return obj
            def read_body(self):
                return {"auto_fix": False, "interval_min": 45}
        h = H()
        stats.handle(h, "POST")
        self.assertEqual(stats.scfg()["interval_min"], 45)
        self.assertFalse(stats.scfg()["auto_fix"])

    def test_unknown_route(self):
        class H:
            path = "/api/st/nope"
            def send_json(self, obj, code=200):
                self.code = code
                return obj
            def read_body(self):
                return {}
        h = H()
        stats.handle(h, "GET")
        self.assertEqual(h.code, 404)


class LegacyPanelStatsDefaultsTests(unittest.TestCase):
    """اللوحة الرئيسية panel.py تستخدم stats_lib، وليس autovideo.panel.stats."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_scfg = stats_lib.SCFG
        stats_lib.SCFG = os.path.join(self.tmp.name, "stats_cfg.json")

    def tearDown(self):
        stats_lib.SCFG = self._orig_scfg
        self.tmp.cleanup()

    def test_legacy_panel_automatic_repairs_are_disabled_by_default(self):
        self.assertFalse(stats_lib.scfg()["auto_fix"])

    def test_legacy_panel_preserves_explicit_saved_opt_in(self):
        Path(stats_lib.SCFG).write_text(
            json.dumps({"auto_fix": True}), encoding="utf-8")
        self.assertTrue(stats_lib.scfg()["auto_fix"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
