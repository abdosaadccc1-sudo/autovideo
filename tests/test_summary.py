#!/usr/bin/env python3
"""سطر ملخص التشغيل: بيقرا من سجلات المستودع، وما بيكسرش لو حاجة ناقصة."""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.report import summary as s


class PrepRecordTests(unittest.TestCase):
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
            "published": {"at": "2026-12-28T08:36:38+0200",
                          "yt_video_id": "dVaeNShQtTI",
                          "fb_video_id": "1144475871731385"},
        }
        base.update(extra)
        return base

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

    def test_the_youtube_id_is_read_from_video_id(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(published={"video_id": "dVaeNShQtTI"}))
        self.assertIn("يوتيوب dVaeNShQtTI", s.line_for("2026-12-28", "video"))

    def test_a_missing_record_says_so_instead_of_failing(self):
        line = s.line_for("2026-12-29", "video")
        self.assertIn("مفيش سجل تجهيز", line)

    def test_problems_are_counted_and_the_first_one_shows(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(status="failed", problems=["فحص الحقائق اتخطى", "مفيش صوت"]))
        line = s.line_for("2026-12-28", "video")
        self.assertIn("مشاكل: 2", line)
        self.assertIn("فحص الحقائق اتخطى", line)

    def test_problems_stored_as_a_json_string_still_count(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(problems='["مشكلة واحدة"]'))
        self.assertIn("مشاكل: 1", s.line_for("2026-12-28", "video"))

    def test_platform_ids_fall_back_to_the_history_row(self):
        self._write("prep/2026-12-28-video.json",
                    self._record(title="عنوان في التاريخ", published={}))
        self._write("history.json", [{"title": "عنوان في التاريخ", "yt": "abc123",
                                      "fb": True, "ig": "ig999", "tt": False}])
        line = s.line_for("2026-12-28", "video")
        self.assertIn("يوتيوب abc123", line)
        self.assertIn("إنستجرام ig999", line)
        self.assertIn("فيسبوك —", line, "True مش معرّف منصة")

    def test_a_missing_source_file_says_not_available(self):
        self.assertIn("مش متاح", s.line_for("2026-12-28", "adhkar"))
        self.assertIn("مش متاح", s.line_for("2026-12-28", "quran"))

    def test_adhkar_counts_the_slots_of_the_day(self):
        self._write("adhkar_done.json", {
            "2026-12-28|08:00|1": {"status": "success"},
            "2026-12-28|20:00|1": {"status": "success"},
            "2026-12-28|22:00|1": {"status": "failed"},
            "2026-12-27|20:00|1": {"status": "success"},
        })
        line = s.line_for("2026-12-28", "adhkar")
        self.assertIn("3 مواعيد", line)
        self.assertIn("نجح 2", line)
        self.assertIn("آخر 22:00", line)

    def test_a_source_with_no_rows_today_is_not_a_failure(self):
        self._write("adhkar_done.json", {"2026-12-27|20:00|1": {"status": "success"}})
        line = s.line_for("2026-12-28", "adhkar")
        self.assertIn("مفيش تشغيل النهاردة", line)

    def test_quran_counts_the_segments(self):
        self._write("quran_history.json", [
            {"surah": 16, "t": "2026-12-28 07:47"},
            {"surah": 18, "t": "2026-12-28 09:10"},
            {"surah": 2, "t": "2026-12-27 07:47"},
        ])
        line = s.line_for("2026-12-28", "quran")
        self.assertIn("2 مقاطع", line)
        self.assertIn("آخر 09:10", line)

    def test_quotes_show_the_platforms_of_the_day(self):
        self._write("history.json", [
            {"date": "2026-12-28 05:31", "type": "quote", "fb": "ok", "ig": "skipped"},
            {"date": "2026-12-27 05:31", "type": "quote", "fb": "old"},
        ])
        line = s.line_for("2026-12-28", "quote")
        self.assertIn("1 ·", line)
        self.assertIn("فيسبوك ✓", line)
        self.assertIn("إنستجرام —", line, "skipped مش منشور")

    def test_a_broken_history_file_does_not_raise(self):
        self._write("prep/2026-12-28-video.json", self._record(published={}))
        with open(s.HISTORY, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIn("تجهيز: ready", s.line_for("2026-12-28", "video"))

    def test_the_title_is_shortened(self):
        self._write("prep/2026-12-28-video.json", self._record(title="ط" * 200))
        line = s.line_for("2026-12-28", "video")
        self.assertLess(len(line), 400)

    def test_summary_runs_over_several_slots(self):
        self._write("prep/2026-12-28-video.json", self._record())
        self._write("prep/2026-12-28-adhkar.json", self._record(slot="adhkar", title="أذكار الصباح"))
        lines = s.summary("2026-12-28", ["video", "adhkar", "quran"])
        self.assertEqual(len(lines), 3)
        self.assertIn("adhkar", lines[1])
        self.assertIn("quran", lines[2])


if __name__ == "__main__":
    unittest.main()
