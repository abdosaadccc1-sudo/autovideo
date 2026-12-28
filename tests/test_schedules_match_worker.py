#!/usr/bin/env python3
"""الجدول المكتوب لازم يطابق اللي بينفّذ فعلاً (worker.js + wrangler.toml).

كان في تعارض حقيقي: config/schedules.json كان بيقول سلوتات الأذكار
08:00/14:00/20:00 و cron من أربع تعبيرات، والكود بينفّذ 05:30/17:00/22:00
بتعبير واحد كل نص ساعة. أي حد يقرا الملف كان هيبني على جدول مش موجود.
"""
import unittest

import helpers  # noqa: F401

from autovideo import schedules


class WorkerMatchTests(unittest.TestCase):
    def test_the_file_matches_the_code(self):
        self.assertEqual(schedules.check_worker(), [])

    def test_the_worker_slots_are_read_from_the_code(self):
        slots = schedules.worker_slots()
        self.assertGreaterEqual(len(slots), 7)
        cairo = [s["cairo"] for s in slots]
        self.assertEqual(cairo, sorted(cairo, key=lambda t: (int(t[:2]), int(t[3:]))))
        for s in slots:
            self.assertTrue(s["workflow"], s)
            self.assertTrue(s["inputs"], s)

    def test_the_adhkar_slots_run_the_carousel(self):
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        for cairo in ("05:30", "17:00", "22:00"):
            self.assertEqual(by_cairo[cairo]["inputs"].get("pipeline"), "carousel", cairo)
            self.assertEqual(by_cairo[cairo]["inputs"].get("publish"), "true", cairo)

    def test_the_verse_slot_is_still_the_carousel_at_15(self):
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        self.assertEqual(by_cairo["15:00"]["inputs"].get("pipeline"), "carousel")

    def test_the_video_slot_and_its_prep_lead(self):
        data = schedules.load()
        self.assertEqual(data["executor"]["prep_lead_hours"], 10)
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        self.assertEqual(by_cairo["08:30"]["workflow"], "main.yml")
        # التجهيز ١٠ ساعات قبل 08:30 = 22:30 القاهرة
        self.assertEqual(data["executor"]["worker_crons_utc"], ["0,30 * * * *"])


    def test_worker_does_not_retry_dispatch_without_slot_identity(self):
        from pathlib import Path
        source = Path("ops/scheduler/worker.js").read_text(encoding="utf-8")
        self.assertNotIn("res.status === 422", source)
        self.assertIn("لا نعيد dispatch بمدخلات", source)

    def test_manual_dispatch_endpoint_requires_private_post_authorization(self):
        from pathlib import Path
        source = Path("ops/scheduler/worker.js").read_text(encoding="utf-8")
        self.assertIn("env.SCHEDULER_RUN_TOKEN", source)
        self.assertIn('request.method !== "POST"', source)
        self.assertIn('supplied !== `Bearer ${expected}`', source)
        self.assertNotIn("token_length:", source)

    def test_the_legacy_panel_times_follow_the_worker_now(self):
        adhkar = schedules.slots("adhkar")["days"]["0"]
        self.assertEqual([s["t"] for s in adhkar], ["05:30", "17:00", "22:00"])
        self.assertEqual([s["c"] for s in adhkar], [0, 0, 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
