#!/usr/bin/env python3
"""حالة دوران الأذكار لازم تتحفظ في الريبو بعد كل تشغيل.

التشغيل على Actions بيبدأ من نسخة نضيفة، و`.adhkar_state.json` هو اللي بيعرف
الاختيار يبدأ من بعد آخر ذكر. لو ما اتحفظش، كل تشغيل بياخد أول ذكر في التصنيف
وبيرفع نفس الريل تاني (٣٠ ديسمبر ٢٠٢٦).
"""
import os
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import state_commit


def _git(repo, *args):
    return subprocess.run(["git"] + list(args), cwd=repo, capture_output=True,
                          text=True)


class AdhkarStateCommitTests(unittest.TestCase):
    def test_files_include_adhkar_rotation_state(self):
        self.assertIn(".adhkar_state.json", state_commit.FILES)
        self.assertIn("adhkar_done.json", state_commit.FILES)

    def test_commit_includes_adhkar_state_even_when_ignored(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = tmp.name
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "t@example.com")
        _git(repo, "config", "user.name", "t")
        with open(os.path.join(repo, ".gitignore"), "w") as f:
            f.write(".adhkar_state.json\nadhkar_done.json\n")
        with open(os.path.join(repo, "README.md"), "w") as f:
            f.write("hi\n")
        _git(repo, "add", ".gitignore", "README.md")
        _git(repo, "commit", "-qm", "base")

        with open(os.path.join(repo, ".adhkar_state.json"), "w") as f:
            f.write('{"by_cat": {"0": "6"}}')
        with open(os.path.join(repo, "adhkar_done.json"), "w") as f:
            f.write('{"2026-12-30|05:30|0": {"status": "success"}}')

        status = state_commit.commit(base=repo, log=lambda *_: None, push=False)
        self.assertEqual(status, "committed")
        names = _git(repo, "show", "--name-only", "--pretty=format:", "HEAD").stdout
        self.assertIn(".adhkar_state.json", names)
        self.assertIn("adhkar_done.json", names)


if __name__ == "__main__":
    unittest.main()
