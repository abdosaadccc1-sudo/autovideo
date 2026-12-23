#!/usr/bin/env python3
"""كل موديول بيتشغل بـ `-m` لازم يكون له نقطة تشغيل حقيقية.

الحالة اللي الاختبار ده بيمنعها: `autovideo/pipeline/build.py` كان من غير
بلوك `if __name__ == "__main__"`، فـ `python -m autovideo.pipeline.build`
— وده السطر اللي زر البدء في اللوحة بيشغّله (panel/jobs.py) واللي في
README — كان بيستورد الموديول ويخرج بكود 0 من غير ما ينفّذ أي حاجة.
الاختبارات الـ440 كانت خضرا لأنها بتنادي build.main() مباشرة، ومحدش جرّب
سطر الأوامر نفسه.

الاختبارات اللي بتشغّل الموديول فعلاً مابتشغّلش إلا build، لأنه الوحيد
اللي بيفشل بسرعة وآمن (بيوقف عند تجهيز مجلد work قبل أي نت أو ffmpeg).
الباقي بيتأكد من مصدره إن عنده بلوك __main__ بينفّذ حاجة، لأن تشغيله
الحقيقي بينشر فيديو.
"""
import ast
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.pipeline import build

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(BASE, "autovideo")

# أي سطر بيشغّل موديول كعملية: ["-m", "autovideo.xxx"]
LAUNCH_RE = re.compile(r'"-m"\s*,\s*"(autovideo\.[A-Za-z0-9_.]+)"')

KNOWN = {
    "autovideo.pipeline.build",
    "autovideo.adhkar.auto",
    "autovideo.adhkar.manual",
    "autovideo.adhkar.reel_video",
    "autovideo.quotes.auto",
    "autovideo.quran.video",
}


def launched_modules():
    """{اسم الموديول: {الملفات اللي بتشغله}} من كود الحزمة كله."""
    found = {}
    for root, dirs, files in os.walk(PKG):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for mod in LAUNCH_RE.findall(text):
                found.setdefault(mod, set()).add(os.path.relpath(path, BASE))
    return found


def module_file(mod):
    return os.path.join(PKG, *mod.split(".")[1:]) + ".py"


def main_guard(path):
    """(فيه بلوك __main__؟, البلوك بينفّذ حاجة؟)"""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), path)
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        t = node.test
        if not isinstance(t, ast.Compare) or len(t.comparators) != 1:
            continue
        if not (isinstance(t.left, ast.Name) and t.left.id == "__name__"):
            continue
        right = t.comparators[0]
        if not (isinstance(right, ast.Constant) and right.value == "__main__"):
            continue
        calls = [n for stmt in node.body for n in ast.walk(stmt) if isinstance(n, ast.Call)]
        return bool(node.body), bool(calls)
    return False, False


class LaunchedModulesTests(unittest.TestCase):
    def test_launch_sites_are_found(self):
        found = launched_modules()
        # لو الـ regex بطل يلاقي حاجة، الاختبار لازم يفشل مش يعدّي فاضي.
        self.assertGreaterEqual(len(found), len(KNOWN))
        self.assertLessEqual(KNOWN, set(found))

    def test_every_launched_module_exists(self):
        for mod in launched_modules():
            self.assertTrue(os.path.isfile(module_file(mod)), mod)

    def test_every_launched_module_has_a_main_guard(self):
        for mod in sorted(launched_modules()):
            path = module_file(mod)
            has_block, does_something = main_guard(path)
            self.assertTrue(has_block, "%s بيتشغل بـ -m ومفيش فيه بلوك __main__" % mod)
            self.assertTrue(does_something,
                            "بلوك __main__ في %s موجود بس مش بينفّذ أي حاجة" % mod)


class BuildCliTests(unittest.TestCase):
    def test_cli_returns_zero_when_main_finishes(self):
        with mock.patch.object(build, "main", return_value="SUCCESS"):
            self.assertEqual(build.cli(), 0)

    def test_cli_returns_one_and_says_so_when_main_raises(self):
        out = io.StringIO()
        with mock.patch.object(build, "main", side_effect=RuntimeError("boom")):
            with contextlib.redirect_stdout(out):
                code = build.cli()
        self.assertEqual(code, 1)
        self.assertIn("BUILD FAILED", out.getvalue())
        self.assertIn("RuntimeError", out.getvalue())
        self.assertIn("boom", out.getvalue())

    def _cli_with(self, result, job, errors=None):
        out = io.StringIO()
        with mock.patch.object(build, "main", return_value=result), \
             mock.patch.object(build.state, "load", return_value={"job": job}), \
             mock.patch.object(build.upload_log, "tail_errors",
                               return_value=errors or []):
            with contextlib.redirect_stdout(out):
                code = build.cli()
        return code, out.getvalue()

    def test_an_incomplete_required_upload_fails_the_run(self):
        # تشغيل أخضر من غير نشر هو بالظبط اللي مينفعش يعدي
        code, text = self._cli_with(
            "INCOMPLETE", {"required_uploads": {"yt": True, "fb": True},
                           "video_id": "yt-1", "title": "عنوان"})
        self.assertEqual(code, 1)
        self.assertIn("PUBLISH INCOMPLETE", text)
        self.assertIn("Facebook", text)

    def test_the_message_names_the_platform_and_the_reason(self):
        code, text = self._cli_with(
            "INCOMPLETE", {"required_uploads": {"fb": True}, "title": "عنوان"},
            errors=[{"platform": "facebook", "title": "عنوان",
                     "reason": "permanent", "body": "رمز الصفحة غير صالح"}])
        self.assertEqual(code, 1)
        self.assertIn("Facebook - رمز الصفحة غير صالح", text)

    def test_a_platform_that_is_not_required_stays_green(self):
        code, text = self._cli_with(
            "INCOMPLETE", {"required_uploads": {"yt": True, "ig": False},
                           "video_id": "yt-1"})
        self.assertEqual(code, 0)
        self.assertNotIn("PUBLISH INCOMPLETE", text)

    def test_a_complete_publish_exits_zero(self):
        code, _ = self._cli_with(
            "SUCCESS", {"required_uploads": {"yt": True, "fb": True},
                        "video_id": "yt-1", "fb_video_id": "fb-1"})
        self.assertEqual(code, 0)

    def test_cli_treats_hold_before_upload_as_a_clean_stop(self):
        with mock.patch.object(build, "main",
                               side_effect=PermanentError("hold_before_upload")):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(build.cli(), 0)

    def test_cli_reports_other_permanent_errors(self):
        out = io.StringIO()
        with mock.patch.object(build, "main",
                               side_effect=PermanentError("config.json مش موجود")):
            with contextlib.redirect_stdout(out):
                code = build.cli()
        self.assertEqual(code, 1)
        self.assertIn("BUILD FAILED", out.getvalue())

    def test_dash_m_really_runs_main(self):
        """`python -m autovideo.pipeline.build` لازم يوصل لـ main فعلاً.

        بنعمل جذر مؤقت فيه نسخة من الحزمة وconfig.json فاضي، وفيه ملف اسمه
        work مكان المجلد، فـ main() بتفشل على طول عند تجهيز مجلد العمل: من
        غير نت ولا ffmpeg ولا أي نشر. الموديول اللي من غير بلوك __main__
        كان بيخرج هنا بكود 0 وبصمت، وده بالظبط اللي بنمنعه.
        """
        tmp = tempfile.mkdtemp()
        try:
            shutil.copytree(PKG, os.path.join(tmp, "autovideo"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as f:
                f.write("{}")
            with open(os.path.join(tmp, "work"), "w", encoding="utf-8") as f:
                f.write("")
            env = dict(os.environ, PYTHONPATH=tmp)
            r = subprocess.run([sys.executable, "-m", "autovideo.pipeline.build"],
                               cwd=tmp, env=env, capture_output=True, text=True,
                               timeout=120)
            output = (r.stdout or "") + (r.stderr or "")
            self.assertNotEqual(r.returncode, 0,
                                "الموديول خرج بكود 0 من غير ما ينفّذ main: " + output[-400:])
            self.assertIn("BUILD FAILED", output)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
