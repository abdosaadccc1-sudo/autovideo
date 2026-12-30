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

    def test_the_adhkar_slots_run_the_approved_path(self):
        # ٢٩ ديسمبر: الثلاثة مواعيد أذكار لازم تروح لمسار adhkar بالفئة الصحيحة.
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        self.assertEqual(by_cairo["05:30"]["inputs"].get("pipeline"), "adhkar")
        self.assertEqual(by_cairo["05:30"]["inputs"].get("adhkar_category"), "0")
        for cairo in ("05:30", "17:00", "22:00"):
            self.assertEqual(by_cairo[cairo]["inputs"].get("publish"), "true", cairo)
        for cairo, category in (("17:00", "0"), ("22:00", "1")):
            self.assertEqual(by_cairo[cairo]["inputs"].get("pipeline"), "adhkar", cairo)
            self.assertEqual(by_cairo[cairo]["inputs"].get("adhkar_category"), category, cairo)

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


    def test_worker_maps_scheduled_utc_to_cairo_with_dst(self):
        import json, shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node مش متاح")
        script = (
            "const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');"
            "const cut=src.indexOf('async function dispatch');"
            "const api=eval(src.slice(0,cut)+'; ({slotKey,cairoStamp})');"
            "const dates=['2026-01-01T03:30:00Z','2026-07-01T02:30:00Z'];"
            "console.log(JSON.stringify(dates.map(x=>api.slotKey(x))));")
        out = subprocess.check_output([node, "-e", script,
                                       "ops/scheduler/worker.js"], text=True)
        self.assertEqual(json.loads(out), ["05:30", "05:30"])

    def test_publish_at_uses_cairo_calendar_date_in_summer(self):
        import json, shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node مش متاح")
        script = (
            "const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');"
            "const cut=src.indexOf('async function dispatch');"
            "const api=eval(src.slice(0,cut)+'; ({SCHEDULE,publishAtFor})');"
            "const slot=api.SCHEDULE.find(x=>x.cairo==='08:30');"
            "console.log(api.publishAtFor(slot,new Date('2026-06-27T19:30:00Z')));")
        out = subprocess.check_output([node, "-e", script,
                                       "ops/scheduler/worker.js"], text=True).strip()
        self.assertEqual(out, "2026-06-28 08:30")

    def test_the_legacy_panel_times_follow_the_worker_now(self):
        adhkar = schedules.slots("adhkar")["days"]["0"]
        self.assertEqual([s["t"] for s in adhkar], ["05:30", "17:00", "22:00"])
        self.assertEqual([s["c"] for s in adhkar], [0, 0, 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
