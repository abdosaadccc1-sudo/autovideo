#!/usr/bin/env python3
"""نظافة الريبو: مفيش ملف بيغطي موديول من المكتبة القياسية، ومفيش نسخ مكررة.

`fcntl.py` في جذر الريبو بيغطي موديول fcntl القياسي على لينكس لأن جذر الريبو
بيبقى في sys.path، فأي `import fcntl` بيتحول للملف الغلط. الاختبار ده بيمنع
رجوعه، وبيمنع كمان ملفات زي "report_views (2).py".
"""
import os
import re
import sys
import unittest

import helpers  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", "work", "node_modules", ".venv", "venv"}
STDLIB = set(getattr(sys, "stdlib_module_names", ()))
DUP_RX = re.compile(r"\(\d+\)|\s-\s?[Cc]opy|_copy\b|\bcopy\s*\d")


def _walk():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            yield os.path.relpath(os.path.join(base, f), ROOT)


class HygieneTests(unittest.TestCase):
    def test_no_repo_file_shadows_a_stdlib_module(self):
        bad = []
        for rel in _walk():
            if not rel.endswith(".py") or os.sep in rel:
                continue
            name = os.path.basename(rel)[:-3]
            if name in STDLIB:
                bad.append(rel)
        self.assertEqual(bad, [], "ملفات في جذر الريبو بتغطي موديولات قياسية: %s" % bad)

    def test_no_duplicate_file_names(self):
        bad = [rel for rel in _walk() if DUP_RX.search(os.path.basename(rel))]
        self.assertEqual(bad, [], "ملفات مكررة: %s" % bad)

    def test_requirements_are_pinned(self):
        path = os.path.join(ROOT, "requirements.txt")
        loose = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if not line:
                    continue
                if "==" not in line or ">=" in line:
                    loose.append(line)
        self.assertEqual(loose, [], "حزم مش مثبتة: %s" % loose)


if __name__ == "__main__":
    unittest.main()
