#!/usr/bin/env python3
"""خريطة النشر `publish_slots` متولّدة من worker.js، مش مكتوبة بإيد."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401

from autovideo import schedules

ROOT = Path(__file__).resolve().parent.parent


class PublishSlotsTests(unittest.TestCase):
    def test_the_map_has_the_seven_live_slots(self):
        slots = schedules.publish_slots()
        self.assertEqual(len(slots), 7)
        self.assertEqual([s["cairo"] for s in slots],
                         ["05:30", "06:30", "07:30", "08:30", "15:00", "17:00", "22:00"])

    def test_sorted_by_utc_and_cairo_is_utc_plus_two(self):
        slots = schedules.publish_slots()
        self.assertEqual([s["utc"] for s in slots], sorted(s["utc"] for s in slots))
        for s in slots:
            h, m = [int(x) for x in s["utc"].split(":")]
            ch, cm = [int(x) for x in s["cairo"].split(":")]
            self.assertEqual((ch * 60 + cm), (h * 60 + m) + 120,
                             "القاهرة في ديسمبر = UTC+2: %r" % s)

    def test_every_slot_has_a_workflow_and_a_pipeline(self):
        for s in schedules.publish_slots():
            self.assertTrue(s["workflow"])
            self.assertTrue(s["pipeline"], s)
            self.assertIn(s["pipeline"], ("adhkar", "quran", "quotes", "carousel", "video"))

    def test_the_video_slot_is_the_0830_one_not_2230(self):
        # ٢٢:٣٠ في slots القديم مش موعد نشر الفيديو؛ ده اللي كان بيضلّل اللوحة.
        video = [s for s in schedules.publish_slots() if s["pipeline"] == "video"]
        self.assertEqual([s["cairo"] for s in video], ["08:30"])

    def test_it_is_generated_from_worker_js_not_written_by_hand(self):
        # نغيّر worker.js في نسخة مؤقتة: الخريطة لازم تتغيّر معاه.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "ops" / "scheduler").mkdir(parents=True)
            src = (ROOT / "ops" / "scheduler" / "worker.js").read_text(encoding="utf-8")
            self.assertIn('cairo: "17:00"', src)
            changed = src.replace('{ utc: "15:00", cairo: "17:00"',
                                  '{ utc: "15:45", cairo: "17:45"')
            self.assertNotEqual(changed, src)
            (base / "ops" / "scheduler" / "worker.js").write_text(changed, encoding="utf-8")
            shutil.copy(ROOT / "ops" / "scheduler" / "wrangler.toml",
                        base / "ops" / "scheduler" / "wrangler.toml")
            slots = schedules.publish_slots(str(base))
            self.assertIn("17:45", [s["cairo"] for s in slots])
            self.assertNotIn("17:00", [s["cairo"] for s in slots])

    def test_a_slot_written_in_another_shape_fails_loudly(self):
        # سلوت بصيغة مش زي النمط كان بيتشال بصمت؛ دلوقتي لازم يرمي خطأ.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "ops" / "scheduler").mkdir(parents=True)
            src = (ROOT / "ops" / "scheduler" / "worker.js").read_text(encoding="utf-8")
            broken = src.replace('{ utc: "15:00", cairo: "17:00", label: "أذكار المساء",',
                                 "{ utc: '15:00', cairo: '17:00', label: 'أذكار المساء',", 1)
            self.assertNotEqual(broken, src)
            (base / "ops" / "scheduler" / "worker.js").write_text(broken, encoding="utf-8")
            shutil.copy(ROOT / "ops" / "scheduler" / "wrangler.toml",
                        base / "ops" / "scheduler" / "wrangler.toml")
            with self.assertRaises(ValueError):
                schedules.publish_slots(str(base))

    def test_no_drift_between_worker_js_and_schedules_json(self):
        self.assertEqual(schedules.check_worker(), [])
        self.assertEqual(schedules.check_publish_slots(), [])

    def test_slots_block_is_marked_deprecated(self):
        data = json.loads((ROOT / "config" / "schedules.json").read_text(encoding="utf-8"))
        self.assertIn("_slots_deprecated", data)
        self.assertIn("publish_slots", data["_slots_deprecated"])


if __name__ == "__main__":
    unittest.main()
