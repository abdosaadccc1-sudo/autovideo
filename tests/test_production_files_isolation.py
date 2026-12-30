#!/usr/bin/env python3
"""التستات مايلمسش ملفات الإنتاج (upload_errors.jsonl / history.json / state.json).

كانت الاختبارات بتكتب في الملفات الحقيقية: فشل رفع وهمي في سجل الأخطاء، وسطر
نشر وهمي في السجل، وحالة وهمية. أي لوحة أو تقرير بيقرا الملفات دي كان بيقول
كلام غلط (حصل ٣٠ ديسمبر: «الثامبنيل بيفشل مع كل فيديو» وده كان أثر تست).
"""
import hashlib
import json
import os
import unittest
from pathlib import Path

import helpers  # noqa: F401  (بيظبط مسارات الاختبار قبل الاستيراد)

from autovideo import history, state, upload_log

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION = {
    "upload_errors.jsonl": upload_log.UPLOAD_LOG,
    "history.json": history.HIST_FILE,
    "state.json": state.STATE_FILE,
}


def _digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


class IsolationTests(unittest.TestCase):
    def test_the_paths_point_outside_the_repository(self):
        for name, path in PRODUCTION.items():
            self.assertFalse(str(Path(path).resolve()).startswith(str(ROOT)),
                             "%s لسه جوه الريبو: %s" % (name, path))

    def test_writing_in_a_test_does_not_touch_the_repo_files(self):
        before = {n: _digest(os.path.join(ROOT, n)) for n in PRODUCTION}

        upload_log.log_upload_error("YouTube thumbnail", {"title": "t"},
                                    403, "upload_failed", "video vid: HTTP 403 no")
        history.add({"kind": "video@06:30", "title": "تست - لازم مايتسجلش"}, custom={})
        state.save({"job": {"video_id": "TESTONLY"}})

        after = {n: _digest(os.path.join(ROOT, n)) for n in PRODUCTION}
        self.assertEqual(before, after, "اختبار كتب في ملف إنتاج")

        # واتكتبت فعلاً في المسار المؤقت، مش ضاعت
        rows = [json.loads(x) for x in Path(upload_log.UPLOAD_LOG).read_text(
            encoding="utf-8").splitlines() if x.strip()]
        self.assertTrue(any(r.get("platform") == "YouTube thumbnail" for r in rows))
        self.assertIn("TESTONLY", Path(state.STATE_FILE).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
