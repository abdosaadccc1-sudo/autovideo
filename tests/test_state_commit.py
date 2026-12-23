#!/usr/bin/env python3
"""حفظ الحالة في الريبو بعد كل تشغيل، والحارس اللي بيمنع النشر المكرر.

التشغيل على Actions بيبدأ من نسخة نضيفة، فلو الحالة ما اتحفظتش كل تشغيل بينسى
اللي اتنشر. والجدولة لازم ترفض تشتغل على حالة سايبة مهمة مفتوحة.
"""
import json
import os
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo import state, state_commit


def _git(repo, *args):
    return subprocess.run(["git"] + list(args), cwd=repo, capture_output=True,
                          text=True)


class CommitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "t")
        with open(os.path.join(self.repo, ".gitignore"), "w") as f:
            f.write("state.json\nhistory.json\n")
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("hi\n")
        _git(self.repo, "add", ".gitignore", "README.md")
        _git(self.repo, "commit", "-qm", "base")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, obj):
        with open(os.path.join(self.repo, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)

    def _log(self):
        return _git(self.repo, "log", "--format=%s").stdout.strip().splitlines()

    def test_a_gitignored_state_file_is_committed_with_the_run_and_ids(self):
        self._write("state.json", {"used_topics": [], "job": {"video_id": "abc123"},
                                   "run": {"id": "42", "finished": True}})
        self._write("history.json", [{"topic": "x"}])
        ok = state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        self.assertTrue(ok)
        self.assertEqual(self._log()[0], "state: run 42 (yt=abc123)")
        files = _git(self.repo, "show", "--name-only", "--format=", "HEAD").stdout
        self.assertIn("state.json", files)
        self.assertIn("history.json", files)

    def test_no_change_means_no_commit(self):
        self._write("state.json", {"used_topics": []})
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        before = self._log()
        self.assertFalse(state_commit.commit(base=self.repo, log=self.logs.append,
                                             push=False))
        self.assertEqual(self._log(), before)
        self.assertTrue(any("مفيش تغيير" in m for m in self.logs), self.logs)

    def test_a_failing_push_is_logged_and_never_raises(self):
        self._write("state.json", {"used_topics": [], "run": {"id": "7"}})
        ok = state_commit.commit(base=self.repo, log=self.logs.append, push=True)
        self.assertTrue(ok, "الـcommit اتعمل حتى لو الرفع فشل")
        self.assertTrue(any("push فشل" in m for m in self.logs), self.logs)

    def test_no_state_files_at_all_is_harmless(self):
        self.assertFalse(state_commit.commit(base=self.repo, log=self.logs.append))
        self.assertTrue(any("مفيش ملفات حالة" in m for m in self.logs), self.logs)

    def test_the_message_names_every_published_platform(self):
        st = {"job": {"video_id": "y1", "fb_video_id": "f2", "ig_media_id": "i3",
                      "tiktok_done": True, "tiktok_id": "t4"},
              "run": {"id": "99"}}
        self.assertEqual(state_commit.message(st),
                         "state: run 99 (yt=y1, fb=f2, ig=i3, tt=t4)")


class MidJobGuardTests(unittest.TestCase):
    """تشغيل مجدول على حالة فيها مهمة مفتوحة = رفض، مش نشر تاني."""

    def test_an_unfinished_run_with_an_open_job_is_refused(self):
        st = {"run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "scenes": [{}]}}
        why = state.mid_job_reason(st, "41")
        self.assertIn("40", why)
        self.assertIn("مهمة مفتوحة", why)

    def test_a_finished_run_is_fine(self):
        st = {"run": {"id": "40", "finished": True},
              "job": {"uploaded": True, "video_id": "v"}}
        self.assertEqual(state.mid_job_reason(st, "41"), "")

    def test_an_unfinished_run_that_never_reached_a_job_is_fine(self):
        st = {"run": {"id": "40", "finished": False}, "job": None}
        self.assertEqual(state.mid_job_reason(st, "41"), "")

    def test_a_completed_job_left_by_an_unfinished_run_is_fine(self):
        st = {"run": {"id": "40", "finished": False},
              "job": {"uploaded": True, "video_id": "v"}}
        self.assertEqual(state.mid_job_reason(st, "41"), "")

    def test_an_uncertain_upload_is_refused(self):
        st = {"run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "yt_upload_uncertain": True}}
        self.assertNotEqual(state.mid_job_reason(st, "41"), "")

    def test_the_same_run_is_never_blocked(self):
        st = {"run": {"id": "41", "finished": False},
              "job": {"uploaded": False}}
        self.assertEqual(state.mid_job_reason(st, "41"), "")

    def test_begin_and_end_run_mark_the_state(self):
        st = {}
        rid = state.begin_run(st, "55")
        self.assertEqual(rid, "55")
        self.assertFalse(st["run"]["finished"])
        state.end_run(st)
        self.assertTrue(st["run"]["finished"])
        self.assertIn("ended", st["run"])


class ScheduledRunGuardTests(unittest.TestCase):
    """build.main بيمسك الحالة قبل أي شغل في التشغيل المجدول."""

    def test_a_scheduled_run_stops_before_publishing_on_a_mid_job_state(self):
        from unittest import mock
        from autovideo.pipeline import build
        from autovideo.errors import PermanentError
        st = {"used_topics": [], "run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "scenes": [{}]}}
        with mock.patch.object(build.state, "load", return_value=st), \
                mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule",
                                             "GITHUB_RUN_ID": "41"}), \
                mock.patch.object(build, "pace"):
            with self.assertRaises(PermanentError) as ctx:
                build.main(cfg={})
        self.assertIn("تشغيل مجدول اترفض", str(ctx.exception))

    def test_a_manual_run_is_not_blocked_by_the_guard(self):
        st = {"used_topics": [], "run": {"id": "40", "finished": False},
              "job": {"uploaded": False}}
        # الحارس بيخص الجدولة بس: التشغيل اليدوي بياخد نفس الحالة ويكمّل
        self.assertEqual(state.mid_job_reason(st, "41") == "", False)
        with_manual = dict(st)
        with_manual["run"] = {"id": "41", "finished": False}
        self.assertEqual(state.mid_job_reason(with_manual, "41"), "")


if __name__ == "__main__":
    unittest.main()
