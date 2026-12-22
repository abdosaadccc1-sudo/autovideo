#!/usr/bin/env python3
"""panel/smart.py: المنسّق الذكي."""
import datetime
import json
import os
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo.panel import smart


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (smart.CFGF, smart.STF, smart.LOGF, smart.PRAYF)
        smart.CFGF = os.path.join(self.tmp.name, "smart_cfg.json")
        smart.STF = os.path.join(self.tmp.name, "smart_state.json")
        smart.LOGF = os.path.join(self.tmp.name, "smart.log")
        smart.PRAYF = os.path.join(self.tmp.name, "smart_prayer.json")
        Path(smart.PRAYF).write_text(json.dumps({
            "2026-12-17": {"Fajr": "05:10", "Dhuhr": "11:55", "Asr": "14:45",
                           "Maghrib": "17:00", "Isha": "18:20"}}), encoding="utf-8")

    def tearDown(self):
        (smart.CFGF, smart.STF, smart.LOGF, smart.PRAYF) = self._orig
        self.tmp.cleanup()

    def test_plan_has_slots_sorted_and_spaced(self):
        plan = smart.build_plan(datetime.date(2026, 12, 17))
        self.assertTrue(plan)
        times = [s["t"] for s in plan]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(s["status"] == "pending" for s in plan))

    def test_disabled_slot_is_skipped(self):
        smart.wj(smart.CFGF, {"on": {"quote_1": False}})
        keys = [s["key"] for s in smart.build_plan(datetime.date(2026, 12, 17))]
        self.assertNotIn("quote_1", keys)

    def test_friday_moves_the_noon_quote_earlier(self):
        plan = {s["key"]: s["t"] for s in smart.build_plan(datetime.date(2026, 12, 18))}
        self.assertIn("quote_2", plan)
        self.assertLess(plan["quote_2"], "11:55")

    def test_defaults_are_dry_run_and_off(self):
        c = smart.cfg()
        self.assertFalse(c["enabled"])
        self.assertTrue(c["dry_run"])

    def test_state_is_rebuilt_on_a_new_day(self):
        Path(smart.STF).write_text(json.dumps({"date": "2020-01-01", "slots": []}),
                                   encoding="utf-8")
        st = smart.state()
        self.assertEqual(st["date"], datetime.date.today().isoformat())
        self.assertTrue(st["slots"])

    def test_dry_run_slot_does_nothing(self):
        res, note = smart.run_slot({"type": "quote", "key": "quote_1"},
                                   {"dry_run": True, "plat": {}}, {})
        self.assertEqual(res, "ok")
        self.assertIn("تجربة", note)

    def test_adhkar_category_lookup(self):
        fake = {"cats": [{"i": 0, "n": "أذكار الصباح"}, {"i": 1, "n": "أذكار المساء"},
                         {"i": 2, "n": "أذكار النوم"}]}
        import unittest.mock as m
        with m.patch("autovideo.adhkar.library.load", lambda: fake):
            self.assertEqual(smart.adhkar_cat("adhkar_morning"), 0)
            self.assertEqual(smart.adhkar_cat("adhkar_sleep"), 2)

    def test_page_is_served(self):
        class H:
            path = "/smart"
            def send_bytes(self, data, ctype):
                self.data = data
                return data
            def send_json(self, obj, code=200):
                self.obj = obj
                return obj
            def read_body(self):
                return {}
        h = H()
        smart.handle(h, "GET")
        self.assertIn("الجدولة الذكية", h.data.decode("utf-8"))

    def test_unknown_smart_route(self):
        class H:
            path = "/api/smart/nope"
            def send_json(self, obj, code=200):
                self.code = code
                return obj
            def read_body(self):
                return {}
        h = H()
        smart.handle(h, "GET")
        self.assertEqual(h.code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
