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

    def test_carousel_slot_stays_build_only_until_approved_samples_are_identified(self):
        row = self.entry("13:00")
        self.assertIn('pipeline: "carousel"', row)
        self.assertIn('publish: "false"', row)
        self.assertIn('slot_hour: "15"', row)

    def test_pipeline_slots_send_explicit_idempotency_keys(self):
        expected = {
            "03:30": "adhkar@05:30", "04:30": "quran@06:30",
            "05:30": "quotes@07:30", "13:00": "carousel@15:00",
            "15:00": "adhkar@17:00", "20:00": "adhkar@22:00",
        }
        for utc, slot_key in expected.items():
            self.assertIn('slot_key: "%s"' % slot_key, self.entry(utc))

    def test_main_video_slot_uses_two_phase_prep_then_publish(self):
        # The 08:30 trigger must consume the artifact prepared 10 hours earlier,
        # not silently fall back to the legacy build-and-publish mode.
        self.assertIn('entry.inputs.mode = "publish"', self.source)
        self.assertIn('entry.inputs.publish_at = publishAtFor(due, fired)', self.source)
        self.assertIn('entry.inputs.mode = "prep"', self.source)
        self.assertIn('keyOf(minutesOf(e.cairo) - PREP_LEAD_MIN) === key', self.source)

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

    def test_no_unwired_post_dispatch_verifier_is_claimed(self):
        self.assertNotIn("verifyAndAlert", self.source)
        self.assertNotIn("verifyAndRetry", self.source)

    def test_failed_dispatch_is_alerted_without_automatic_retry(self):
        self.assertIn("async function alertDispatchFailure", self.source)
        self.assertIn("لم تتم إعادة الإرسال تلقائيًا", self.source)
        self.assertIn('alertDispatchFailure(entry, r, "publish", env)', self.source)
        self.assertIn('alertDispatchFailure(entry, r, "prep", env)', self.source)
        self.assertIn("transport outcome uncertain", self.source)

    def test_iana_timezone_matches_winter_and_summer_cairo_slots(self):
        import json
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node مش متاح")
        script = (
            "const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');"
            "const cut=src.indexOf('async function dispatch');"
            "const api=eval(src.slice(0,cut)+'; ({SCHEDULE,slotKey,publishAtFor})');"
            "const slot=api.SCHEDULE.find(e=>e.workflow==='main.yml');"
            "const inputs=JSON.parse(process.argv[2]);"
            "console.log(JSON.stringify(inputs.map(x=>({key:api.slotKey(x.at),"
            "publish:api.publishAtFor(slot,new Date(x.at))}))));"
        )
        cases = [
            {"at": "2026-01-15T03:30:00Z"},
            {"at": "2026-05-01T02:30:00Z"},
            {"at": "2026-05-01T05:30:00Z"},
            {"at": "2026-04-30T19:30:00Z"},
        ]
        out = subprocess.check_output(
            [node, "-e", script, str(WORKER), json.dumps(cases)], text=True
        )
        rows = json.loads(out)
        self.assertEqual(rows[0]["key"], "05:30")
        self.assertEqual(rows[1]["key"], "05:30")
        self.assertEqual(rows[2]["publish"], "2026-05-01 08:30")
        self.assertEqual(rows[3]["publish"], "2026-05-01 08:30")

    def test_worker_is_cron_only_and_has_no_public_dispatch_endpoint(self):
        self.assertNotIn("async fetch(request, env)", self.source)
        wrangler = (WORKER.parent / "wrangler.toml").read_text(encoding="utf-8")
        self.assertIn("workers_dev = false", wrangler)
        self.assertNotIn("workers_dev = true", wrangler)


if __name__ == "__main__":
    unittest.main()
