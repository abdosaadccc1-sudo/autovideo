#!/usr/bin/env python3
"""سطر ملخص التشغيل: بيقرا من سجلات المستودع، وما بيكسرش لو حاجة ناقصة."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.report import summary as s


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_prep = s.PREP_DIR
        self.old_history = s.HISTORY
        self.old_root = s.ROOT
        s.ROOT = self.tmp.name
        s.PREP_DIR = os.path.join(self.tmp.name, "prep")
        s.HISTORY = os.path.join(self.tmp.name, "history.json")
        os.makedirs(s.PREP_DIR)

    def tearDown(self):
        s.PREP_DIR = self.old_prep
        s.HISTORY = self.old_history
        s.ROOT = self.old_root

    def _write(self, name, payload):
        with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

    def _record(self, **extra):
        base = {
            "slot": "video", "status": "ready", "publish_at": "2026-12-28 08:30",
            "title": "كيف تُصلح صلاتك عند السهو؟", "problems": [],
            "published": {"at": "2026-12-28T08:36:38+0200", "video_id": "dVaeNShQtTI",
                          "fb_video_id": "1144475871731385"},
        }
        base.update(extra)
        return base

    # ---------- الفيديو: سجل التجهيز ----------

    def test_a_published_slot_puts_the_ids_on_one_line(self):
        self._write("prep/2026-12-28-video.json", self._record())
        line = s.line_for("2026-12-28", "video")
        self.assertIn("2026-12-28 08:30", line)
        self.assertIn("يوتيوب dVaeNShQtTI", line)
        self.assertIn("فيسبوك 1144475871731385", line)
        self.assertIn("إنستجرام —", line)
        self.assertIn("تجهيز: ready", line)
        self.assertIn("مفيش مشاكل", line)
        self.assertEqual(len(line.splitlines()), 1, "سطر واحد بس")

    def test_a_missing_record_says_so_instead_of_failing(self):
        self.assertIn("مفيش سجل تجهيز", s.line_for("2026-12-29", "video"))

    def test_problems_are_counted_and_the_first_one_shows(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(status="failed", problems=["فحص الحقائق اتخطى", "مفيش صوت"]))
        line = s.line_for("2026-12-28", "video")
        self.assertIn("مشاكل: 2", line)
        self.assertIn("فحص الحقائق اتخطى", line)

    def test_problems_stored_as_a_json_string_still_count(self):
        self._write("prep/2026-12-28-video.json", self._record(problems='["مشكلة واحدة"]'))
        self.assertIn("مشاكل: 1", s.line_for("2026-12-28", "video"))

    def test_platform_ids_fall_back_to_the_history_row(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(title="عنوان في التاريخ", published={}))
        self._write("history.json", [{"title": "عنوان في التاريخ", "date": "2026-12-28 08:36",
                                      "kind": "video@08:30", "yt": "abc123",
                                      "fb": True, "ig": "ig999", "tt": False}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("يوتيوب abc123", line)
        self.assertIn("إنستجرام ig999", line)
        self.assertIn("فيسبوك —", line, "True مش معرّف منصة")

    def test_a_broken_history_file_does_not_raise(self):
        self._write("prep/2026-12-28-video.json", self._record(published={}))
        with open(s.HISTORY, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIn("تجهيز: ready", s.line_for("2026-12-28", "video"))

    def test_the_title_is_shortened(self):
        self._write("prep/2026-12-28-video.json", self._record(title="ط" * 200))
        self.assertLess(len(s.line_for("2026-12-28", "video")), 400)

    # ---------- القرآن والاقتباسات: سجل النشر ----------

    def test_quran_reads_the_publish_log(self):
        self._write("history.json", [
            {"date": "2026-12-28 04:34", "topic": "سُورَةُ الفُرۡقَانِ | الآيات 27-39",
             "yt": "ok", "fb": "ok"},
            {"date": "2026-12-27 07:47", "topic": "سُورَةُ الأَنبِيَاءِ | الآيات 10-22", "yt": "ok"},
        ])
        line = s.line_for("2026-12-28", "quran")
        self.assertIn("quran · 1 ·", line)
        self.assertIn("يوتيوب ✓", line)
        self.assertIn("فيسبوك ✓", line)

    def test_quotes_show_the_platforms_of_the_day(self):
        self._write("history.json", [
            {"date": "2026-12-28 05:31", "type": "quote", "fb": "ok", "ig": "skipped"},
            {"date": "2026-12-27 05:31", "type": "quote", "fb": "old"},
        ])
        line = s.line_for("2026-12-28", "quote")
        self.assertIn("1 ·", line)
        self.assertIn("فيسبوك ✓", line)
        self.assertIn("إنستجرام —", line, "skipped مش منشور")

    def test_a_day_without_publications_says_so(self):
        self._write("history.json", [])
        self.assertIn("مفيش تشغيل النهاردة", s.line_for("2026-12-28", "quran"))
        self.assertIn("مفيش تشغيل النهاردة", s.line_for("2026-12-28", "quote"))

    # ---------- استكمال المعرّفات من سطر التاريخ ----------

    def _record_without_ids(self, **extra):
        rec = self._record()
        rec["published"] = {"at": "2026-12-28T08:36:38+0200", "video_id": "dVaeNShQtTI"}
        rec.update(extra)
        return rec

    def test_a_matching_row_on_the_same_day_fills_the_missing_id(self):
        self._write("prep/2026-12-28-video.json", self._record_without_ids())
        self._write("history.json", [{
            "id": "h1", "date": "2026-12-28 08:36", "kind": "video@08:30",
            "title": "كيف تُصلح صلاتك عند السهو؟", "fb": "1144475871731385"}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("فيسبوك 1144475871731385", line)

    def test_the_same_title_on_another_day_does_not_lend_its_ids(self):
        self._write("prep/2026-12-28-video.json", self._record_without_ids())
        self._write("history.json", [{
            "id": "h1", "date": "2026-12-20 08:36", "kind": "video@08:30",
            "title": "كيف تُصلح صلاتك عند السهو؟", "fb": "999999999"}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("فيسبوك —", line)
        self.assertNotIn("999999999", line)

    def test_two_rows_for_the_same_title_are_not_guessed(self):
        self._write("prep/2026-12-28-video.json", self._record_without_ids())
        self._write("history.json", [
            {"id": "h1", "date": "2026-12-28 08:36", "kind": "video@08:30",
             "title": "كيف تُصلح صلاتك عند السهو؟", "fb": "111"},
            {"id": "h2", "date": "2026-12-28 09:10", "kind": "video@09:00",
             "title": "كيف تُصلح صلاتك عند السهو؟", "fb": "222"}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("فيسبوك —", line)
        self.assertNotIn("111", line)
        self.assertNotIn("222", line)

    def test_a_row_from_another_slot_is_ignored(self):
        self._write("prep/2026-12-28-video.json", self._record_without_ids())
        self._write("history.json", [{
            "id": "h1", "date": "2026-12-28 05:30", "kind": "adhkar@05:30",
            "title": "كيف تُصلح صلاتك عند السهو؟", "fb": "777"}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("فيسبوك —", line)

    # ---------- التجميع ----------

    def test_summary_runs_over_several_slots(self):
        self._write("prep/2026-12-28-video.json", self._record())
        self._write("history.json", [])
        lines = s.summary("2026-12-28", ["video", "quran", "quote"])
        self.assertEqual(len(lines), 3)
        self.assertIn("video", lines[0])
        self.assertIn("quran", lines[1])
        self.assertIn("quote", lines[2])


if __name__ == "__main__":
    unittest.main()
