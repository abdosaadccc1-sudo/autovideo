#!/usr/bin/env python3
"""حفظ الحالة في الريبو بعد كل تشغيل، والحارس اللي بيمنع النشر المكرر.

التشغيل على Actions بيبدأ من نسخة نضيفة، فلو الحالة ما اتحفظتش كل تشغيل بينسى
اللي اتنشر. والجدولة لازم ترفض تشتغل على حالة سايبة مهمة مفتوحة.
"""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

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
        # على CI مفيش GITHUB_RUN_ID فاضي، وrun_label بياخده الأول
        with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": ""}):
            status = state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        self.assertEqual(status, "committed")
        self.assertEqual(self._log()[0], "state: run 42 (yt=abc123)")
        files = _git(self.repo, "show", "--name-only", "--format=", "HEAD").stdout
        self.assertIn("state.json", files)
        self.assertIn("history.json", files)

    def test_no_change_means_no_commit(self):
        self._write("state.json", {"used_topics": []})
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        before = self._log()
        self.assertEqual(state_commit.commit(base=self.repo, log=self.logs.append,
                                             push=False), "no-change")
        self.assertEqual(self._log(), before)
        self.assertTrue(any("مفيش تغيير" in m for m in self.logs), self.logs)

    def test_a_failing_push_is_logged_and_never_raises(self):
        self._write("state.json", {"used_topics": [], "run": {"id": "7"}})
        status = state_commit.commit(base=self.repo, log=self.logs.append, push=True)
        self.assertEqual(status, "push-failed", "الـcommit اتعمل، والرفع فشل")
        self.assertTrue(any("push فشل" in m for m in self.logs), self.logs)

    def test_no_state_files_at_all_is_harmless(self):
        self.assertEqual(state_commit.commit(base=self.repo, log=self.logs.append),
                         "no-files")
        self.assertTrue(any("مفيش ملفات حالة" in m for m in self.logs), self.logs)

    def test_the_message_names_every_published_platform(self):
        st = {"job": {"video_id": "y1", "fb_video_id": "f2", "ig_media_id": "i3",
                      "tiktok_done": True, "tiktok_id": "t4"},
              "run": {"id": "99"}}
        with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": ""}):
            self.assertEqual(state_commit.message(st),
                             "state: run 99 (yt=y1, fb=f2, ig=i3, tt=t4)")


class TrimmedHistoryTests(unittest.TestCase):
    """اللي بيتدفع للريبو: حقول المنع والاستكمال بس، من غير مسارات ولا جسم مهمة."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "t")
        with open(os.path.join(self.repo, ".gitignore"), "w") as f:
            f.write("state.json\nhistory.json\n")
        _git(self.repo, "add", ".gitignore")
        _git(self.repo, "commit", "-qm", "base")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def _full_history(self):
        return [
            {"id": "h1", "date": "2026-12-23 09:00", "kind": "adhkar@2026-12-23 05:30", "topic": "الأهرامات",
             "title": "سر الأهرامات", "yt": "v1", "fb": None, "tt": True,
             "want": {"yt": True, "fb": False},
             "saved": "/data/data/com.termux/files/home/storage/video.mp4",
             "image_path": "/storage/emulated/0/autovideo/1.jpg",
             "platform_copy": {"yt": {"description": "وصف طويل " * 40}},
             "job": {"scenes": [{"narration": "نص", "image_prompt": "برومبت"}],
                     "description": "وصف", "tags": ["وسم"]}},
            {"id": "h2", "date": "2026-12-22 09:00", "topic": "النيل",
             "title": "النيل", "video_id": "v2"},
        ]

    def test_the_committed_history_has_no_paths_and_no_job_body(self):
        with open(os.path.join(self.repo, "history.json"), "w", encoding="utf-8") as f:
            json.dump(self._full_history(), f, ensure_ascii=False)
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        blob = _git(self.repo, "show", "HEAD:history.json").stdout
        self.assertNotIn("termux", blob)
        self.assertNotIn("/storage/emulated", blob)
        self.assertNotIn("image_prompt", blob)
        self.assertNotIn("platform_copy", blob)
        rows = json.loads(blob)
        self.assertEqual(rows[0]["topic"], "الأهرامات")
        self.assertEqual(rows[0]["id"], "h1")
        self.assertEqual(rows[0]["kind"], "adhkar@2026-12-23 05:30")
        self.assertEqual(rows[0]["yt"], "v1")
        self.assertEqual(rows[1]["video_id"], "v2")
        self.assertNotIn("job", rows[0])

    def test_the_full_history_stays_on_disk(self):
        with open(os.path.join(self.repo, "history.json"), "w", encoding="utf-8") as f:
            json.dump(self._full_history(), f, ensure_ascii=False)
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        with open(os.path.join(self.repo, "history_full.json"), encoding="utf-8") as f:
            full = json.load(f)
        self.assertIn("job", full[0], "النسخة الكاملة بتفضل محليًا")

    def test_dedupe_still_works_from_the_trimmed_file(self):
        from autovideo import history
        with open(os.path.join(self.repo, "history.json"), "w", encoding="utf-8") as f:
            json.dump(self._full_history(), f, ensure_ascii=False)
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        orig = history.HIST_FILE
        history.HIST_FILE = os.path.join(self.repo, "history.json")
        try:
            topics = history.recent_topics(60)
        finally:
            history.HIST_FILE = orig
        self.assertIn("الأهرامات", topics)
        self.assertIn("النيل", topics)
    def test_slot_dedupe_kind_survives_the_trimmed_commit(self):
        from autovideo import history
        today = __import__("time").strftime("%Y-%m-%d")
        slot = "adhkar@" + today + " 05:30"
        rows = [{"id": "adhkar1", "date": today + " 05:31",
                 "kind": slot, "title": "ذكر الصباح"}]
        with open(os.path.join(self.repo, "history.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        state_commit.commit(base=self.repo, log=self.logs.append, push=False)
        orig = history.HIST_FILE
        history.HIST_FILE = os.path.join(self.repo, "history.json")
        try:
            with mock.patch.dict(os.environ, {"AV_NO_SLOT_GUARD": ""}):
                self.assertTrue(history.published_today(slot))
        finally:
            history.HIST_FILE = orig

    def test_a_failed_push_marks_the_run_as_failed(self):
        from autovideo import config
        with open(os.path.join(self.repo, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"used_topics": [], "run": {"id": "9"}}, f)
        orig = config.BASE
        config.BASE = self.repo
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = state_commit.main()
        finally:
            config.BASE = orig
        self.assertEqual(rc, 1, "الحالة الضايعة مايصحش تبان تشغيل ناجح")
        self.assertIn("::error::STATE COMMIT FAILED", buf.getvalue())

    def test_a_successful_push_returns_zero(self):
        from autovideo import config
        remote = os.path.join(self.tmp.name, "remote.git")
        subprocess.run(["git", "init", "--bare", "-q", remote], check=True)
        _git(self.repo, "remote", "add", "origin", remote)
        # الحفظ بيدفع HEAD:main، فالفرع المحلي لازم يكون main
        _git(self.repo, "branch", "-M", "main")
        _git(self.repo, "push", "-q", "-u", "origin", "main")
        with open(os.path.join(self.repo, "state.json"), "w", encoding="utf-8") as f:
            json.dump({"used_topics": [], "run": {"id": "9"}}, f)
        orig = config.BASE
        config.BASE = self.repo
        try:
            with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": ""}), \
                 contextlib.redirect_stdout(io.StringIO()):
                rc = state_commit.main()
        finally:
            config.BASE = orig
        self.assertEqual(rc, 0)
        # والـcommit وصل للـremote فعلاً
        shown = subprocess.run(["git", "--git-dir", remote, "log", "main",
                                "--format=%s"], capture_output=True, text=True).stdout
        self.assertIn("state: run 9", shown)


class PushRaceTests(unittest.TestCase):
    """الـpush من Actions: فرع صريح، ومحاولة تانية بعد ما ناخد الريموت."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.remote = os.path.join(self.tmp.name, "remote.git")
        subprocess.run(["git", "init", "--bare", "-q", self.remote], check=True)
        self.ours = os.path.join(self.tmp.name, "ours")
        subprocess.run(["git", "clone", "-q", self.remote, self.ours], check=True)
        _git(self.ours, "config", "user.email", "t@example.com")
        _git(self.ours, "config", "user.name", "t")
        _git(self.ours, "checkout", "-q", "-b", "main")
        with open(os.path.join(self.ours, ".gitignore"), "w") as f:
            f.write("state.json\nhistory.json\n")
        with open(os.path.join(self.ours, "README.md"), "w") as f:
            f.write("hi\n")
        _git(self.ours, "add", ".gitignore", "README.md")
        _git(self.ours, "commit", "-qm", "base")
        _git(self.ours, "push", "-q", "-u", "origin", "main")
        self.logs = []

    def _other_clone_commits(self):
        other = os.path.join(self.tmp.name, "other")
        subprocess.run(["git", "clone", "-q", "-b", "main", self.remote, other], check=True)
        _git(other, "config", "user.email", "o@example.com")
        _git(other, "config", "user.name", "o")
        with open(os.path.join(other, "other.txt"), "w") as f:
            f.write("x\n")
        _git(other, "add", "other.txt")
        _git(other, "commit", "-qm", "other")
        _git(other, "push", "-q", "origin", "main")

    def _write_state(self):
        path = os.path.join(self.ours, "state.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"used_topics": ["الأهرامات"], "run": {"id": "9"}}, f,
                      ensure_ascii=False)
        return path

    def test_a_detached_checkout_pushes_to_main_by_branch_name(self):
        self._write_state()
        _git(self.ours, "checkout", "-q", "--detach")
        status = state_commit.commit(base=self.ours, log=self.logs.append)
        self.assertEqual(status, "committed", self.logs)
        shown = subprocess.run(["git", "--git-dir", self.remote, "log", "main",
                                "--format=%s"], capture_output=True, text=True).stdout
        self.assertIn("state: run", shown)

    def test_a_rejected_push_fetches_resets_and_pushes_again(self):
        self._write_state()
        self._other_clone_commits()          # الريموت بقى قدامنا
        status = state_commit.commit(base=self.ours, log=self.logs.append)
        self.assertEqual(status, "committed", self.logs)
        files = subprocess.run(["git", "--git-dir", self.remote, "ls-tree", "-r",
                                "--name-only", "main"], capture_output=True,
                               text=True).stdout
        self.assertIn("other.txt", files, "شغل التاني فضل موجود")
        self.assertIn("state.json", files, "وحالتنا كمان اترفعت")
        with open(os.path.join(self.ours, "state.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["used_topics"], ["الأهرامات"])

    def test_the_message_carries_the_current_run_id(self):
        self._write_state()
        os.environ["GITHUB_RUN_ID"] = "777"
        try:
            state_commit.commit(base=self.ours, log=self.logs.append)
        finally:
            os.environ.pop("GITHUB_RUN_ID", None)
        shown = subprocess.run(["git", "--git-dir", self.remote, "log", "main",
                                "--format=%s"], capture_output=True, text=True).stdout
        self.assertIn("state: run 777", shown)
        self.assertNotIn("state: run 9", shown)


class ConcurrencyTests(unittest.TestCase):
    def test_every_state_writing_workflow_shares_one_group(self):
        import yaml
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            ".github", "workflows")
        groups = {}
        for name in sorted(os.listdir(base)):
            if not name.endswith((".yml", ".yaml")):
                continue
            with open(os.path.join(base, name), encoding="utf-8") as f:
                doc = yaml.safe_load(f) or {}
            if not isinstance(doc, dict) or "concurrency" not in doc:
                continue
            # الـworkflow اللي بيقرا بس (contents: read) مابيكتبش حالة، فمجموعة
            # الـconcurrency بتاعته مالهاش علاقة بقفل الحالة: tests-branch مثلًا
            # بيلغي التشغيل القديم على نفس الفرع عشان يوفّر دقايق.
            perms = doc.get("permissions")
            if isinstance(perms, dict) and str(perms.get("contents", "")).strip().lower() == "read":
                continue
            groups[name] = doc["concurrency"]["group"]
        self.assertTrue(groups, "مفيش workflow فيه concurrency")
        # apply-patch بقى يقدر يشتغل على فرع تاني، فطابوره بيبقى خاص بالفرع
        # ده؛ على main لازم يفضل على نفس طابور الحالة عشان ما يتزاحمش مع
        # تشغيلات الفيديو اللي بتكتب state.json.
        ap = groups.pop("apply-patch.yml", "")
        self.assertIn("autovideo-state", ap)
        self.assertIn("inputs.branch", ap)
        self.assertEqual(set(groups.values()), {"autovideo-state"}, groups)


class MidJobGuardTests(unittest.TestCase):
    """تشغيل مجدول على حالة فيها مهمة مفتوحة = رفض، مش نشر تاني."""

    def test_a_normal_failure_does_not_lock_the_schedule(self):
        # فشل عادي ساب مهمة مفتوحة: الجدولة لازم تكمل، والفيديو اللي مرفعش
        # (publish=false) اختيار مش عطل. قبل كده ده كان بيقفل التشغيل المجدول.
        st = {"run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "scenes": [{}], "last_result": "INCOMPLETE"}}
        self.assertEqual(state.mid_job_reason(st, "41"), "")

    def test_an_uncertain_upload_from_an_unfinished_run_is_refused(self):
        st = {"run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "yt_upload_uncertain": True}}
        why = state.mid_job_reason(st, "41")
        self.assertIn("40", why)
        self.assertIn("مش متأكد", why)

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

    def test_a_normally_finished_job_is_not_incomplete(self):
        self.assertFalse(state.is_incomplete(
            {"uploaded": False, "last_result": "SUCCESS"}))
        self.assertFalse(state.is_incomplete(
            {"uploaded": False, "last_result": "INCOMPLETE"}))
        self.assertFalse(state.is_incomplete(
            {"uploaded": False, "last_result": "SCRIPT_ONLY"}))

    def test_a_job_that_crashed_mid_run_is_still_incomplete(self):
        self.assertTrue(state.is_incomplete({"uploaded": False, "scenes": [{}]}))

    def test_an_uncertain_upload_is_incomplete_even_after_a_normal_end(self):
        self.assertTrue(state.is_incomplete(
            {"uploaded": False, "last_result": "SUCCESS", "yt_upload_uncertain": True}))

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

    def test_a_scheduled_run_stops_before_publishing_on_an_uncertain_upload(self):
        from unittest import mock
        from autovideo.pipeline import build
        from autovideo.errors import PermanentError
        st = {"used_topics": [], "run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "scenes": [{}], "yt_upload_uncertain": True}}
        with mock.patch.object(build.state, "load", return_value=st), \
                mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule",
                                             "GITHUB_RUN_ID": "41"}), \
                mock.patch.object(build, "pace"):
            with self.assertRaises(PermanentError) as ctx:
                build.main(cfg={})
        self.assertIn("تشغيل مجدول اترفض", str(ctx.exception))

    def test_a_normal_open_job_does_not_block_a_scheduled_run(self):
        # فشل عادي (أو تشغيل بـpublish=false) بيسيب مهمة مفتوحة، والجدولة
        # لازم تكمل: اللي بيمنعها رفع مش متأكد منه بس.
        st = {"used_topics": [], "run": {"id": "40", "finished": False},
              "job": {"uploaded": False, "last_result": "INCOMPLETE"}}
        self.assertEqual(state.mid_job_reason(st, "41"), "")
        with_manual = dict(st)
        with_manual["run"] = {"id": "41", "finished": False}
        self.assertEqual(state.mid_job_reason(with_manual, "41"), "")

class TestLeftoverTests(unittest.TestCase):
    """سطور "… - None" اللي كتبتها اختبارات الأذكار القديمة مش نشر حقيقي."""

    def test_a_none_row_with_no_platform_id_is_dropped(self):
        rows = [
            {"id": 1, "topic": "أذكار المساء", "title": "أذكار المساء - None",
             "want": {"yt": True, "fb": False, "tt": False, "ig": False},
             "yt": None, "fb": None, "tt": False, "ig": None},
            {"id": 2, "topic": "قصة", "title": "قصة حقيقية", "yt": "abc"},
        ]
        clean, dropped = state_commit.drop_test_leftovers(rows, log=lambda m: None)
        self.assertEqual(dropped, 1)
        self.assertEqual([r["id"] for r in clean], [2])

    def test_a_none_row_that_really_published_is_kept(self):
        rows = [{"id": 3, "title": "أذكار المساء - None", "yt": "vid-1"},
                {"id": 4, "title": "أذكار المساء - None", "fb": "fb-1"},
                {"id": 5, "title": "أذكار المساء - None",
                 "job": {"video_id": "vid-2"}}]
        clean, dropped = state_commit.drop_test_leftovers(rows, log=lambda m: None)
        self.assertEqual(dropped, 0)
        self.assertEqual(len(clean), 3)

    def test_a_normal_row_that_mentions_none_inside_the_title_is_kept(self):
        rows = [{"id": 6, "title": "None - أذكار المساء", "yt": None}]
        clean, dropped = state_commit.drop_test_leftovers(rows, log=lambda m: None)
        self.assertEqual(dropped, 0)

    def test_the_cleanup_runs_when_history_is_committed(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = tmp.name
        hist = os.path.join(base, "history.json")
        with open(hist, "w", encoding="utf-8") as f:
            json.dump([{"id": 1, "title": "أذكار المساء - None", "yt": None},
                       {"id": 2, "title": "قصة", "yt": "abc"}], f, ensure_ascii=False)
        state_commit.trim_history_file(base, log=lambda m: None)
        rows = json.load(open(hist, encoding="utf-8"))
        self.assertEqual([r["id"] for r in rows], [2])


if __name__ == "__main__":
    unittest.main()
