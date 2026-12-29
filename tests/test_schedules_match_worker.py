#!/usr/bin/env python3
"""الجدول المكتوب لازم يطابق اللي بينفّذ فعلاً (worker.js + wrangler.toml).

كان في تعارض حقيقي: config/schedules.json كان بيقول سلوتات الأذكار
08:00/14:00/20:00 و cron من أربع تعبيرات، والكود بينفّذ 05:30/17:00/22:00
بتعبير واحد كل نص ساعة. أي حد يقرا الملف كان هيبني على جدول مش موجود.
"""
import unittest
from pathlib import Path

import yaml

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
            if s["workflow"] is None:
                self.assertFalse(s["inputs"], s)
            else:
                self.assertTrue(s["inputs"], s)

    def test_adhkar_slots_use_the_adhkar_pipeline_and_explicit_categories(self):
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        for cairo, category in (("05:30", "0"), ("17:00", "0"), ("22:00", "1")):
            self.assertEqual(by_cairo[cairo]["inputs"].get("pipeline"), "adhkar", cairo)
            self.assertEqual(by_cairo[cairo]["inputs"].get("adhkar_category"), category, cairo)
            self.assertEqual(by_cairo[cairo]["inputs"].get("publish"), "true", cairo)

    def test_carousel_slot_stays_build_only_without_approved_manifest(self):
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        self.assertEqual(by_cairo["15:00"]["inputs"].get("pipeline"), "carousel")
        self.assertEqual(by_cairo["15:00"]["inputs"].get("publish"), "false")
        self.assertEqual(by_cairo["15:00"]["inputs"].get("slot_hour"), "15")

    def test_the_video_slot_and_its_prep_lead(self):
        data = schedules.load()
        self.assertEqual(data["executor"]["prep_lead_hours"], 10)
        by_cairo = {s["cairo"]: s for s in schedules.worker_slots()}
        self.assertEqual(by_cairo["08:30"]["workflow"], "main.yml")
        # التجهيز ١٠ ساعات قبل 08:30 = 22:30 القاهرة
        self.assertEqual(data["executor"]["worker_crons_utc"], ["0,30 * * * *"])

    def test_worker_dispatch_inputs_exist_in_target_workflow_contract(self):
        root = Path(__file__).resolve().parents[1]
        contracts = {}
        for workflow in ("pipelines.yml", "main.yml"):
            data = yaml.load((root / ".github" / "workflows" / workflow).read_text(
                encoding="utf-8"), Loader=yaml.BaseLoader)
            contracts[workflow] = set(
                (((data or {}).get("on") or {}).get("workflow_dispatch") or {})
                .get("inputs", {}).keys())
        for slot in schedules.worker_slots():
            workflow = slot["workflow"]
            if not workflow:
                continue
            missing = set((slot.get("inputs") or {}).keys()) - contracts[workflow]
            self.assertFalse(missing, "%s %s sends undeclared inputs: %s" %
                             (slot["cairo"], workflow, sorted(missing)))

    def test_carousel_slot_hour_reaches_the_carousel_cli(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "pipelines.yml").read_text(
            encoding="utf-8")
        self.assertIn('slot_hour:', workflow)
        self.assertIn('SLOT_HOUR: ${{ inputs.slot_hour }}', workflow)
        self.assertIn('slot_hour=os.environ.get("SLOT_HOUR", "")', 
                      (root / "autovideo" / "carousel" / "auto.py").read_text(
                          encoding="utf-8"))

    def test_the_legacy_panel_times_follow_the_worker_now(self):
        adhkar = schedules.slots("adhkar")["days"]["0"]
        self.assertEqual([s["t"] for s in adhkar], ["05:30", "17:00", "22:00"])
        self.assertEqual([s["c"] for s in adhkar], [0, 0, 1])

    def test_legacy_panel_quran_and_quote_times_follow_the_worker_now(self):
        quran = schedules.slots("quran")["days"]
        quotes = schedules.slots("quotes")["days"]
        for day in "0123456":
            self.assertEqual((quran[day]["h"], quran[day]["m"]), (6, 30))
            self.assertEqual((quotes[day]["h"], quotes[day]["m"]), (7, 30))


if __name__ == "__main__":
    unittest.main(verbosity=2)
