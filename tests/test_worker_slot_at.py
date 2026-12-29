#!/usr/bin/env python3
"""slot_at: هوية الموعد بتتبعت من الـWorker، مش ساعة بدء الـrunner.

pipelines.yml بيقرا slot_at من GITHUB_EVENT_PATH (autovideo/history.py)، فمفتاح
السلوت في السجل بيفضل الموعد الأصلي حتى لو الـrunner اتأخر. من غير الحقل ده
المفتاح كان بياخد وقت بدء التشغيل، و18:05 لسلوت 17:00 يبقى سلوت تاني.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "ops" / "scheduler" / "worker.js"

DRIVER = r'''
const { pathToFileURL } = await import("node:url");
const [workerPath, scheduledTime] = process.argv.slice(2);
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), method: init.method || "GET", body: init.body || null });
  return new Response("{}", { status: 202, headers: { "content-type": "application/json" } });
};
const mod = await import(pathToFileURL(workerPath).href);
const pending = [];
await mod.default.scheduled({ cron: "0,30 * * * *", scheduledTime },
                            { GITHUB_TOKEN: "t" }, { waitUntil: (p) => pending.push(p) });
await Promise.all(pending);
console.log(JSON.stringify(calls));
'''


def _dispatch_inputs(scheduled_time):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node مش متاح على الجهاز ده")
    tmp = tempfile.mkdtemp()
    try:
        mod = os.path.join(tmp, "worker.mjs")
        shutil.copyfile(str(WORKER), mod)
        drv = os.path.join(tmp, "driver.mjs")
        with open(drv, "w", encoding="utf-8") as f:
            f.write(DRIVER)
        out = subprocess.run([node, drv, mod, scheduled_time],
                             capture_output=True, text=True, timeout=180, cwd=tmp)
        if out.returncode:
            raise AssertionError((out.stderr or out.stdout)[-800:])
        calls = json.loads([x for x in out.stdout.splitlines() if x.startswith("[")][-1])
        post = [c for c in calls if c["url"].endswith("/dispatches")][0]
        return json.loads(post["body"])["inputs"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class SlotIdentityTests(unittest.TestCase):
    def test_carousel_slot_sends_its_own_instant_in_utc_winter(self):
        inputs = _dispatch_inputs("2026-12-28T13:00:00Z")  # 15:00 القاهرة = UTC+2
        self.assertEqual(inputs["slot_at"], "2026-12-28T13:00:00.000Z")
        self.assertEqual(inputs["slot_hour"], "15")

    def test_carousel_slot_sends_its_own_instant_in_utc_summer(self):
        inputs = _dispatch_inputs("2026-07-15T12:00:00Z")  # 15:00 القاهرة = UTC+3
        self.assertEqual(inputs["slot_at"], "2026-07-15T12:00:00.000Z")
        self.assertEqual(inputs["slot_hour"], "15")

    def test_the_morning_slot_is_adhkar_with_its_category(self):
        # ٢٩ ديسمبر: ٠٥:٣٠ بقى مسار adhkar (التصميم المعتمد) مش كاروسيل، فمش
        # بياخد slot_hour؛ بياخد تصنيف صريح 0 (أذكار الصباح والمساء) مع slot_at.
        inputs = _dispatch_inputs("2026-12-28T03:30:00Z")  # 05:30 القاهرة
        self.assertEqual(inputs["slot_at"], "2026-12-28T03:30:00.000Z")
        self.assertEqual(inputs["pipeline"], "adhkar")
        self.assertEqual(inputs["adhkar_category"], "0")
        self.assertNotIn("slot_hour", inputs)

    def test_the_video_slot_keeps_publish_at_and_gains_no_slot_at(self):
        inputs = _dispatch_inputs("2026-12-28T06:30:00Z")  # 08:30 القاهرة
        self.assertEqual(inputs["publish_at"], "2026-12-28 08:30")
        self.assertNotIn("slot_at", inputs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
