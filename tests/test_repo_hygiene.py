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
# علامة نسخة: "name (2)" أو "name copy" / "name_copy" / "name-copy".
# العلامة لوحدها مش دليل: لازم يكون فيه ملف شقيق بنفس الاسم من غير العلامة
# (auto_copy.sh مش نسخة من حاجة، لأن مفيش auto.sh).
DUP_MARK_RX = re.compile(r"^(?P<base>.+?)\s*\(\d+\)$")
COPY_MARK_RX = re.compile(r"^(?P<base>.+?)[ _-]+[Cc]opy$")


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
        bad = []
        for base_dir, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            names = set(files)
            for f in files:
                stem, ext = os.path.splitext(f)
                m = DUP_MARK_RX.match(stem) or COPY_MARK_RX.match(stem)
                if not m:
                    continue
                sibling = m.group("base").strip() + ext
                if sibling in names:
                    bad.append(os.path.relpath(os.path.join(base_dir, f), ROOT))
        self.assertEqual(bad, [], "ملفات مكررة (فيها شقيق بنفس الاسم): %s" % bad)

    def test_the_duplicate_check_still_catches_a_real_copy(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name in ("report_views.py", "report_views (2).py", "auto_copy.sh"):
                open(os.path.join(d, name), "w").close()
            bad = []
            names = set(os.listdir(d))
            for f in names:
                stem, ext = os.path.splitext(f)
                m = DUP_MARK_RX.match(stem) or COPY_MARK_RX.match(stem)
                if m and (m.group("base").strip() + ext) in names:
                    bad.append(f)
            self.assertEqual(sorted(bad), ["report_views (2).py"])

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
