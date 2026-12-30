#!/usr/bin/env python3
"""حارس السلوتات: كشف سلوت معاده عدّى ومفيش له run."""
import datetime as dt
import importlib.util
import os
import sys
import unittest
from pathlib import Path

import helpers  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "slot_watchdog", ROOT / "ops" / "scheduler" / "slot_watchdog.py")
watchdog = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watchdog)

UTC = dt.timezone.utc
CAIRO = dt.timezone(dt.timedelta(hours=2))  # ديسمبر: مصر على UTC+2

SLOTS = [
    {"cairo": "17:00", "label": "أذكار المساء", "workflow": "pipelines.yml",
     "inputs": {"pipeline": "adhkar"}},
    {"cairo": "22:00", "label": "دعاء قبل النوم", "workflow": "pipelines.yml",
     "inputs": {"pipeline": "adhkar"}},
]


def ts(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class InstantTests(unittest.TestCase):
    def test_cairo_slot_is_converted_to_utc(self):
        # ١٧:٠٠ القاهرة في ديسمبر = ١٥:٠٠Z
        instant = watchdog.slot_instant("17:00", dt.date(2026, 12, 29), tz=CAIRO)
        self.assertEqual(ts(instant), "2026-12-29T15:00:00Z")

    def test_due_window_includes_the_slot_only_once(self):
        now = dt.datetime(2026, 12, 29, 15, 5, tzinfo=UTC)
        due = watchdog.due_slots(SLOTS, now, lookback_min=20)
        self.assertEqual([s["cairo"] for s in due], ["17:00"])

    def test_slot_outside_the_window_is_ignored(self):
        now = dt.datetime(2026, 12, 29, 16, 30, tzinfo=UTC)
        self.assertEqual(watchdog.due_slots(SLOTS, now, lookback_min=20), [])


class DispatchTests(unittest.TestCase):
    def test_run_near_the_slot_counts_as_dispatched(self):
        instant = watchdog.slot_instant("17:00", dt.date(2026, 12, 29), tz=CAIRO)
        runs = [{"created_at": "2026-12-29T15:01:00Z", "conclusion": "success",
                 "path": ".github/workflows/pipelines.yml"}]
        self.assertTrue(watchdog.has_run(instant, runs))

    def test_run_far_from_the_slot_does_not_count(self):
        instant = watchdog.slot_instant("17:00", dt.date(2026, 12, 29), tz=CAIRO)
        runs = [{"created_at": "2026-12-29T13:01:00Z", "conclusion": "success",
                 "path": ".github/workflows/pipelines.yml"}]
        self.assertFalse(watchdog.has_run(instant, runs))

    def test_missing_slot_is_marked_for_dispatch(self):
        # نفس حالة ٢٩ ديسمبر: ١٧:٠٠ مافيهوش أي run
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T13:00:58Z", "path": ".github/workflows/pipelines.yml"},   # ١٥:٠٠ كاروسيل
                {"created_at": "2026-12-29T06:30:58Z",
                 "path": ".github/workflows/main.yml"}]   # ٠٨:٣٠ فيديو
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["status"], "dispatch")
        self.assertEqual(out[0]["workflow"], "pipelines.yml")
        self.assertEqual(out[0]["issue_title"], "سلوت 2026-12-29 17:00 ما اتبعتش")

    def test_present_slot_is_ok(self):
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T15:00:58Z", "path": ".github/workflows/pipelines.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "ok")

    def test_issue_title_is_stable_for_the_same_slot(self):
        instant = watchdog.slot_instant("22:00", dt.date(2026, 12, 29), tz=CAIRO)
        a = watchdog.issue_title(SLOTS[1], instant, tz=CAIRO)
        b = watchdog.issue_title(SLOTS[1], instant, tz=CAIRO)
        self.assertEqual(a, b)
        self.assertEqual(a, "سلوت 2026-12-29 22:00 ما اتبعتش")


class NoDoublePublishTests(unittest.TestCase):
    def test_slot_already_in_history_is_not_dispatched(self):
        # (أ) مفيش catch-up لسلوت اتنشر خلاص. المفتاح في السجل بالساعة المحلية
        # للعملية = UTC على الـrunners، فسلوت 17:00 القاهرة = `adhkar@15:00`.
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        hist = [{"kind": "adhkar@15:00", "date": "2026-12-29 15:00", "title": "ذكر"}]
        out = watchdog.plan(SLOTS, now, [], tz=CAIRO, history_rows=hist)
        self.assertEqual(out[0]["status"], "published")

    def test_a_cairo_key_in_history_also_counts(self):
        # مسارات pipelines بتكتب المفتاح بتوقيت القاهرة (adhkar@17:00)،
        # والفيديو بيكتب UTC — لازم الاتنين يتحسبوا.
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        hist = [{"kind": "adhkar@17:00", "date": "2026-12-29 17:00", "title": "ذكر"}]
        out = watchdog.plan(SLOTS, now, [], tz=CAIRO, history_rows=hist)
        self.assertEqual(out[0]["status"], "published")

    def test_a_key_from_another_slot_does_not_count(self):
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        hist = [{"kind": "adhkar@22:00", "date": "2026-12-29 22:00", "title": "ذكر"}]
        out = watchdog.plan(SLOTS, now, [], tz=CAIRO, history_rows=hist)
        self.assertEqual(out[0]["status"], "dispatch")

    def test_history_from_another_day_does_not_block(self):
        now = dt.datetime(2026, 12, 29, 15, 6, tzinfo=UTC)
        hist = [{"kind": "adhkar@15:00", "date": "2026-12-28 15:00", "title": "ذكر"}]
        out = watchdog.plan(SLOTS, now, [], tz=CAIRO, history_rows=hist)
        self.assertEqual(out[0]["status"], "dispatch")

    def test_a_run_still_in_progress_counts_as_dispatched(self):
        # (ب) رن لسه شغال = اتبعت، مهما كان وقت إنشائه — يمنع نشر مزدوج.
        now = dt.datetime(2026, 12, 29, 15, 15, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T14:55:00Z", "status": "in_progress",
                 "path": ".github/workflows/pipelines.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "ok")

    def test_a_queued_run_counts_as_dispatched(self):
        now = dt.datetime(2026, 12, 29, 15, 15, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T14:40:00Z", "status": "queued",
                 "path": ".github/workflows/pipelines.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "ok")

    def test_tolerance_covers_a_run_that_started_late(self):
        # تشغيل اتأخر ١٢ دقيقة لسه «اتبعت» (التسامح ١٥).
        now = dt.datetime(2026, 12, 29, 15, 15, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T15:12:00Z", "status": "completed",
                 "path": ".github/workflows/pipelines.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "ok")

    def test_an_active_run_of_another_workflow_does_not_hide_a_missing_slot(self):
        # الريبو فيه رنز شبه دايمة (تستات/state_commit)؛ مايخلّوش الحارس يسكت.
        now = dt.datetime(2026, 12, 29, 15, 15, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T15:05:00Z", "status": "in_progress",
                 "path": ".github/workflows/tests-branch.yml"},
                {"created_at": "2026-12-29T15:06:00Z", "status": "queued",
                 "path": ".github/workflows/watchdog.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "dispatch")

    def test_a_run_of_another_workflow_in_the_window_does_not_count(self):
        now = dt.datetime(2026, 12, 29, 15, 15, tzinfo=UTC)
        runs = [{"created_at": "2026-12-29T15:02:00Z", "status": "completed",
                 "path": ".github/workflows/tests-branch.yml"}]
        out = watchdog.plan(SLOTS, now, runs, tz=CAIRO)
        self.assertEqual(out[0]["status"], "dispatch")

    def test_video_slot_is_notify_only_never_dispatched(self):
        # الفيديو (main.yml): إشعار بس، مفيش إطلاق تلقائي.
        video = [{"cairo": "08:30", "label": "فيديو", "workflow": "main.yml",
                  "inputs": {"publish": "true"}}]
        now = dt.datetime(2026, 12, 30, 6, 40, tzinfo=UTC)
        out = watchdog.plan(video, now, [], tz=CAIRO)
        self.assertEqual(out[0]["status"], "notify")

    def test_catchup_inputs_match_the_worker(self):
        instant = watchdog.slot_instant("17:00", dt.date(2026, 12, 29), tz=CAIRO)
        inputs = watchdog.catchup_inputs(SLOTS[0], instant)
        self.assertEqual(inputs["pipeline"], "adhkar")
        self.assertEqual(inputs["slot_at"], "2026-12-29T15:00:00Z")
        main_slot = {"cairo": "08:30", "workflow": "main.yml", "inputs": {"publish": "true"}}
        mi = watchdog.catchup_inputs(main_slot, instant)
        self.assertEqual(mi["mode"], "publish")
        self.assertEqual(mi["publish_at"], "2026-12-29T15:00:00Z")

    def test_pipeline_name_for_history_key(self):
        self.assertEqual(watchdog._pipeline_of(SLOTS[0]), "adhkar")
        self.assertEqual(watchdog._pipeline_of(
            {"cairo": "08:30", "workflow": "main.yml", "inputs": {}}), "video")


class ScheduleTests(unittest.TestCase):
    def test_the_real_schedule_has_seven_slots(self):
        slots = watchdog.load_slots()
        self.assertEqual(len(slots), 7)
        self.assertIn("17:00", [s["cairo"] for s in slots])


if __name__ == "__main__":
    unittest.main()
