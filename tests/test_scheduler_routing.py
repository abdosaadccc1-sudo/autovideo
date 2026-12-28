"""Regression checks for Cloudflare's production schedule routing."""
from pathlib import Path
import unittest


WORKER = Path(__file__).resolve().parents[1] / "ops" / "scheduler" / "worker.js"


class SchedulerRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKER.read_text(encoding="utf-8")

    def entry(self, utc):
        rows = [line.strip() for line in self.source.splitlines()
                if 'utc: "%s"' % utc in line]
        self.assertEqual(len(rows), 1, "expected one schedule entry for %s" % utc)
        return rows[0]

    def test_morning_adhkar_routes_to_adhkar_category_zero(self):
        row = self.entry("03:30")
        self.assertIn('pipeline: "adhkar"', row)
        self.assertIn('adhkar_category: "0"', row)
        self.assertIn('publish: "true"', row)

    def test_evening_adhkar_routes_to_adhkar_category_zero(self):
        row = self.entry("15:00")
        self.assertIn('pipeline: "adhkar"', row)
        self.assertIn('adhkar_category: "0"', row)
        self.assertIn('publish: "true"', row)

    def test_bedtime_adhkar_routes_to_sleep_category(self):
        row = self.entry("20:00")
        self.assertIn('pipeline: "adhkar"', row)
        self.assertIn('adhkar_category: "1"', row)
        self.assertIn('publish: "true"', row)

    def test_unapproved_carousel_is_build_only(self):
        row = self.entry("13:00")
        self.assertIn('pipeline: "carousel"', row)
        self.assertIn('publish: "false"', row)
        self.assertNotIn('publish: "true"', row)

    def test_worker_uses_iana_cairo_timezone_for_runtime_matching(self):
        self.assertIn('const CAIRO_TZ = "Africa/Cairo"', self.source)
        self.assertIn('timeZone: CAIRO_TZ', self.source)
        self.assertIn('SCHEDULE.find((e) => e.cairo === key)', self.source)
        self.assertIn('keyOf(minutesOf(e.cairo) - PREP_LEAD_MIN) === key', self.source)
        self.assertIn('return cairoStamp(firedAt, slot.cairo)', self.source)

    def test_unavailable_story_and_clip_slots_are_not_misrouted(self):
        self.assertIn('utc: "18:00"', self.source)
        self.assertIn('utc: "19:00"', self.source)
        self.assertIn('label: "قصة", workflow: null', self.source)
        self.assertIn('label: "كليب", workflow: null', self.source)


if __name__ == "__main__":
    unittest.main()
