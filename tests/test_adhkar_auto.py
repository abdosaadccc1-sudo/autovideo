#!/usr/bin/env python3
"""adhkar/auto.py: الأرقام، الجدول، والتنفيذ."""
import datetime
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo import history
from autovideo.adhkar import auto, library

DATA = [{"category": "أذكار الصباح", "audio": "/a.mp3",
         "array": [{"id": 1, "text": "ذكر 1"}, {"id": 2, "text": "ذكر 2"}]},
        {"category": "أذكار المساء", "audio": "/b.mp3",
         "array": [{"id": 11, "text": "ذكر 11"}, {"id": 12, "text": "ذكر 12"},
                   {"id": 13, "text": "ذكر 13"}, {"id": 14, "text": "ذكر 14"}]}]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.raw = os.path.join(d, "adhkar_raw_1.json")
        Path(self.raw).write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
        self.sched = os.path.join(d, "adhkar_schedule.json")
        Path(self.sched).write_text(json.dumps({"days": {}, "fb": False, "save": True}),
                                    encoding="utf-8")
        self.state = os.path.join(d, ".adhkar_state.json")
        self.out = os.path.join(d, "Adhkar")
        os.makedirs(self.out, exist_ok=True)
        # سجل النشر الحقيقي كان بيتلمس من هنا: التشغيل اللي بينشر (وهمي في
        # الاختبار) بيكتب سطر في history.json، وده كان بيزود سطرين في ريبو
        # المشروع كل تشغيل بعنوان "... - None". الاختبار يكتب في ملف مؤقت.
        self.hist = os.path.join(d, "history.json")
        self._orig = (library.RAW_FILE, library.SCHED_FILE, auto.STATE_FILE,
                      auto.LEDGER_FILE, auto.LOG_FILE, auto.OUT_DIR, auto.LOCK_FILE,
                      history.HIST_FILE)
        library.RAW_FILE = self.raw
        history.HIST_FILE = self.hist
        library.SCHED_FILE = self.sched
        auto.STATE_FILE = self.state
        auto.LEDGER_FILE = os.path.join(d, "adhkar_done.json")
        auto.LOG_FILE = os.path.join(d, "adhkar.log")
        auto.OUT_DIR = self.out
        auto.LOCK_FILE = os.path.join(d, ".adhkar_lock")

    def tearDown(self):
        (library.RAW_FILE, library.SCHED_FILE, auto.STATE_FILE,
         auto.LEDGER_FILE, auto.LOG_FILE, auto.OUT_DIR, auto.LOCK_FILE,
         history.HIST_FILE) = self._orig
        self.tmp.cleanup()


class IdsTests(Base):
    def test_first_run_starts_at_beginning(self):
        ids, last = auto.get_next_dhikr_ids(3, self.raw, self.state)
        self.assertEqual(ids, ["11", "12", "13"])
        self.assertEqual(last, "13")

    def test_continues_after_last_and_wraps(self):
        auto.save_state("13", self.state)
        ids, last = auto.get_next_dhikr_ids(3, self.raw, self.state)
        self.assertEqual(ids, ["14", "11", "12"])
        self.assertEqual(last, "12")

    def test_unknown_last_id_starts_over(self):
        auto.save_state("999", self.state)
        ids, _ = auto.get_next_dhikr_ids(2, self.raw, self.state)
        self.assertEqual(ids, ["11", "12"])

    def test_save_state_round_trip(self):
        auto.save_state(14, self.state)
        self.assertEqual(json.load(open(self.state))["last_id"], "14")


def _outcome(**kw):
    base = {"yt_ok": 0, "yt_fail": 0, "fb_ok": 0, "fb_fail": 0, "fb_skip": 0,
            "ig_ok": 0, "ig_fail": 0, "tt_ok": 0, "tt_fail": 0}
    base.update(kw)
    return base


class VerdictTests(unittest.TestCase):
    """عنوان التنبيه لازم يوصف اللي حصل فعلًا، مش «فشل» على طول."""

    def test_all_platforms_land_is_success_with_no_alert(self):
        title, line, landed = auto.publish_verdict(
            _outcome(yt_ok=1, fb_ok=1, ig_ok=1, tt_ok=1))
        self.assertIsNone(title)
        self.assertEqual(landed, 4)
        self.assertIn("يوتيوب 1/1", line)

    def test_three_of_four_is_partial_not_failure(self):
        title, line, landed = auto.publish_verdict(
            _outcome(yt_ok=1, fb_ok=1, ig_ok=1, tt_fail=1))
        self.assertIn("نُشر جزئيًا", title)
        self.assertIn("3 نجح، 1 فشل", title)
        self.assertNotIn("فشل النشر", title)
        self.assertIn("تيك توك مسودة 0/1", line)

    def test_everything_failed_is_failure(self):
        title, line, landed = auto.publish_verdict(
            _outcome(yt_fail=1, fb_fail=1, ig_fail=1, tt_fail=1))
        self.assertEqual(title, "❌ أذكار: فشل النشر")
        self.assertEqual(landed, 0)

    def test_a_tiktok_draft_alone_is_not_a_failure(self):
        # المستخدم بيكمّل مسودة تيك توك بنفسه، فنجاحها لوحدها مش فشل نشر.
        title, line, landed = auto.publish_verdict(
            _outcome(yt_fail=1, tt_ok=1))
        self.assertIn("نُشر جزئيًا", title)
        self.assertIn("1 نجح، 1 فشل", title)
        self.assertEqual(landed, 1)


class CategoryTests(Base):
    def test_real_category_name(self):
        self.assertEqual(auto.category_name(0, self.raw), "أذكار الصباح")

    def test_bad_index_falls_back(self):
        self.assertEqual(auto.category_name(99, self.raw), "أذكار")


class DueSlotTests(unittest.TestCase):
    now = datetime.datetime(2026, 12, 17, 18, 30)   # الخميس = 3

    def _sched(self, slots):
        return {"days": {"3": slots}, "fb": False, "save": True}

    def test_slot_inside_window(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True}])
        self.assertEqual(len(auto.due_slots(s, self.now, {})), 1)

    def test_slot_too_old_is_skipped(self):
        s = self._sched([{"t": "17:00", "c": "1", "on": True}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_future_slot_is_skipped(self):
        s = self._sched([{"t": "19:00", "c": "1", "on": True}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_off_slot_is_skipped(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": False}])
        self.assertEqual(auto.due_slots(s, self.now, {}), [])

    def test_already_done_is_skipped(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True}])
        done = {"2026-12-17|18:15|1": {"status": "success"}}
        self.assertEqual(auto.due_slots(s, self.now, done), [])

    def test_manual_slot_key_includes_id(self):
        s = self._sched([{"t": "18:15", "c": "1", "on": True, "id": 12}])
        key, _ = auto.due_slots(s, self.now, {})[0]
        self.assertEqual(key, "2026-12-17|18:15|1|id=12")


class CategoryPickTests(Base):
    """الدوران لازم يبقى جوّه التصنيف اللي بيتبني: تصنيف 2 فيه 4 أذكار بس."""

    now = datetime.datetime(2026, 12, 17, 18, 30)   # الخميس = 3

    def setUp(self):
        super().setUp()
        data = [
            {"category": "تصنيف 1", "audio": "/a.mp3",
             "array": [{"id": i, "text": "ذكر"} for i in range(1, 25)]},
            {"category": "تصنيف 2", "audio": "/b.mp3",
             "array": [{"id": i, "text": "ذكر"} for i in range(1, 5)]},
            {"category": "تصنيف 3", "audio": "/c.mp3",
             "array": [{"id": i, "text": "ذكر"} for i in range(1, 14)]},
        ]
        Path(self.raw).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_a_category_two_run_picks_only_from_category_two(self):
        ids, _ = auto.get_next_dhikr_ids(3, self.raw, self.state, category=2)
        self.assertTrue(all(1 <= int(i) <= 4 for i in ids), ids)

    def test_the_pick_is_logged_with_its_category(self):
        logs = []
        with mock.patch.object(auto, "log", logs.append), \
             mock.patch.object(auto, "_latest_video", lambda d, previous=None: None), \
             mock.patch.object(auto, "runner", None, create=True):
            auto.run(2, False, True, cfg={"adhkar_dir": self.out},
                     runner=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""),
                     out_dir=self.out, raw_path=self.raw, state_path=self.state)
        text = "\n".join(logs)
        self.assertIn("cat 2 -> dhikrs", text)

    def test_each_category_keeps_its_own_position(self):
        auto.save_state("2", self.state, category=2)
        ids, _ = auto.get_next_dhikr_ids(1, self.raw, self.state, category=2)
        self.assertEqual(ids, ["3"])
        # التصنيف 1 لسه في أوله
        ids1, _ = auto.get_next_dhikr_ids(1, self.raw, self.state, category=1)
        self.assertEqual(ids1, ["1"])

    def test_a_slot_category_wins_over_the_default(self):
        sched = {"days": {str(self.now.weekday()): [{"t": "18:15", "c": "2", "on": True}]},
                 "fb": False, "save": True}
        Path(self.sched).write_text(json.dumps(sched), encoding="utf-8")
        seen = []
        auto.main([], now=self.now, run_fn=lambda cat, fb, save, **kw: seen.append(cat))
        self.assertEqual(seen, [2])

    def test_an_explicit_category_overrides_the_slot(self):
        sched = {"days": {str(self.now.weekday()): [{"t": "18:15", "c": "2", "on": True}]},
                 "fb": False, "save": True}
        Path(self.sched).write_text(json.dumps(sched), encoding="utf-8")
        seen = []
        auto.main(["--cat", "3"], now=self.now,
                  run_fn=lambda cat, fb, save, **kw: seen.append(cat))
        self.assertEqual(seen, [3])

    def test_the_override_is_logged_and_the_slot_is_left_alone(self):
        sched = {"days": {str(self.now.weekday()): [{"t": "18:15", "c": "2", "on": True}]},
                 "fb": False, "save": True}
        Path(self.sched).write_text(json.dumps(sched), encoding="utf-8")
        logs = []
        with mock.patch.object(auto, "log", logs.append):
            auto.main(["--cat", "3"], now=self.now,
                      run_fn=lambda cat, fb, save, **kw: None)
        self.assertIn("--cat 3 بدل تصنيف الموعد 2", "\n".join(logs))

    def test_a_junk_category_keeps_the_slot_category(self):
        sched = {"days": {str(self.now.weekday()): [{"t": "18:15", "c": "2", "on": True}]},
                 "fb": False, "save": True}
        Path(self.sched).write_text(json.dumps(sched), encoding="utf-8")
        seen = []
        auto.main(["--cat", "تلاتة"], now=self.now,
                  run_fn=lambda cat, fb, save, **kw: seen.append(cat))
        self.assertEqual(seen, [2])


class RunTests(Base):
    def setUp(self):
        super().setUp()
        self.calls = []

    def _runner(self, cmd, **kw):
        Path(os.path.join(self.out, "adhkar_20261217_180000.mp4")).write_bytes(b"x" * 20000)
        self.calls.append(("gen", cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def test_youtube_only_when_enabled_and_state_saved(self):
        yt, fb = [], []
        with mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: yt.append(t) or "yt-1"), \
             mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               lambda p, t, d, log=None: fb.append(t) or "fb-1"):
            auto.run(1, fb=True, save=False, dhikr=12, cfg={"upload_youtube": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        # العنوان بقى وصفي من نص الذكر نفسه (347132b)، مش «الذكر 12».
        self.assertEqual(yt, ["أذكار المساء - ذكر 12"])
        self.assertEqual(fb, [], "fb flag is deliberately ignored")

    def test_facebook_comes_from_config_not_the_flag(self):
        fb = []
        with mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               lambda p, t, d, log=None: fb.append(t) or "fb-1"), \
             mock.patch.object(auto.adhkar_publish, "upload_facebook_story",
                               lambda p, cfg, log=None, result=None: True):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_facebook": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        self.assertEqual(fb, ["أذكار المساء - ذكر 12"])

    def test_tiktok_is_an_inbox_draft(self):
        # تيك توك بقى مسودة في الإنبوكس (2b922fa) — المستخدم بينشرها قصة بنفسه.
        # الوقفة بتتفك هنا عشان نتأكد إن المسار نفسه لسه متوصّل.
        lines = []
        with mock.patch.object(auto.tiktok_pause, "paused", lambda log=None: False), \
             mock.patch.object(auto, "log", lambda m, log_file=None: lines.append(m)):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_tiktok": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        self.assertTrue(any("تيك توك" in l for l in lines))
        tt_calls = [c for _k, c in self.calls if any("tiktok_upload.py" in str(x) for x in c)]
        self.assertEqual(len(tt_calls), 1, "لازم ينادي tiktok_upload.py مرة واحدة")

    def test_paused_tiktok_is_skipped_with_one_line_and_no_failure(self):
        # قرار المستخدم ٣٠ ديسمبر ٢٠٢٦: «سبها دلوقت». مفيش محاولة، سطر واحد
        # في السجل، ومفيش فشل للسلوت.
        lines = []
        with mock.patch.object(auto, "log", lambda m, log_file=None: lines.append(m)):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_tiktok": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        tt_calls = [c for _k, c in self.calls if any("tiktok_upload.py" in str(x) for x in c)]
        self.assertEqual(tt_calls, [], "مفيش محاولة رفع على تيك توك")
        pause_lines = [l for l in lines if "موقوف بقرار المستخدم" in l]
        self.assertEqual(len(pause_lines), 1, "سطر واحد بس في السجل")
        self.assertFalse([l for l in lines if "❌ تيك توك" in l], "مفيش سطر فشل")

    def test_facebook_story_result_is_recorded_in_history(self):
        # فشل الستوري مايفشّلش السلوت، بس نتيجته لازم تبان في السجل.
        def story(p, cfg, log=None, result=None):
            if result is not None:
                result.update({"ok": False, "stage": "upload",
                               "reason": "HTTP 400 Video Upload Is Missing"})
            return False
        with mock.patch.object(auto.adhkar_publish, "publish_facebook",
                               lambda p, t, d, log=None: "fb-1"), \
             mock.patch.object(auto.adhkar_publish, "upload_facebook_story", story):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_facebook": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        rows = json.load(open(self.hist, encoding="utf-8"))
        self.assertEqual(rows[-1]["fb_story"],
                         "failed: upload: HTTP 400 Video Upload Is Missing")

    def test_one_dhikr_per_slot(self):
        # قرار المستخدم ٢٧ ديسمبر ٢٠٢٦: فيديو واحد في كل موعد، مش ٣.
        with mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: "yt"):
            auto.run(1, fb=False, cfg={}, runner=self._runner, out_dir=self.out,
                     raw_path=self.raw, state_path=self.state)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(json.load(open(self.state))["last_id"], "11")

    def test_the_history_row_names_the_dhikr_and_never_says_none(self):
        with mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: "yt-1"):
            auto.run(1, fb=False, dhikr=12, cfg={"upload_youtube": True},
                     runner=self._runner, out_dir=self.out, raw_path=self.raw,
                     state_path=self.state)
        rows = json.load(open(self.hist, encoding="utf-8"))
        titles = [r.get("title") for r in rows]
        self.assertEqual(titles, ["أذكار المساء - الذكر 12"])
        self.assertFalse([t for t in titles if "None" in str(t)], titles)
        self.assertEqual(rows[0].get("topic"), "أذكار المساء")

    def test_a_real_run_advances_the_rotation_of_its_category(self):
        # قفل السلوت بيتقفل هنا: الاختبار بيعيد نفس الموعد عمدًا.
        with mock.patch.dict(os.environ, {"AV_NO_SLOT_GUARD": "1"}), \
             mock.patch.object(auto.adhkar_publish, "publish_youtube",
                               lambda p, t, d, log=None: "yt"):
            auto.run(1, fb=False, cfg={"upload_youtube": True}, runner=self._runner,
                     out_dir=self.out, raw_path=self.raw, state_path=self.state)
            auto.run(1, fb=False, cfg={"upload_youtube": True}, runner=self._runner,
                     out_dir=self.out, raw_path=self.raw, state_path=self.state)
        picked = [cmd[cmd.index("--dhikr") + 1] for _kind, cmd in self.calls]
        # تشغيل واحد = ذكر واحد، والتشغيل اللي بعده بيكمّل من اللي بعده.
        self.assertEqual(picked, ["11", "12"])
        state = json.load(open(self.state, encoding="utf-8"))
        self.assertEqual(state["by_cat"]["1"], "12")
        self.assertEqual(state["last_id"], "12")
        rows = json.load(open(self.hist, encoding="utf-8"))
        # سطر السجل لسه بالشكل القديم «الذكر N»؛ العنوان الوصفي للفيديو المنشور.
        self.assertEqual([r["title"] for r in rows],
                         ["أذكار المساء - الذكر 11", "أذكار المساء - الذكر 12"])

    def test_a_category_whose_name_is_none_falls_back_to_adhkar(self):
        data = [{"category": None, "audio": "/a.mp3",
                 "array": [{"id": 1, "text": "ذكر"}]},
                {"category": "  ", "audio": "/b.mp3",
                 "array": [{"id": 1, "text": "ذكر"}]}]
        raw = os.path.join(self.tmp.name, "raw_none.json")
        Path(raw).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(auto.category_name(0, raw), "أذكار")
        self.assertEqual(auto.category_name(1, raw), "أذكار")


class MainTests(Base):
    def test_due_slot_runs_and_ledger_is_marked(self):
        Path(self.sched).write_text(json.dumps(
            {"days": {"3": [{"t": "18:15", "c": "1", "on": True}]},
             "fb": False, "save": True}), encoding="utf-8")
        ran = []
        with mock.patch.object(auto.notify, "notify", lambda *a, **k: True):
            auto.main(argv=[], now=datetime.datetime(2026, 12, 17, 18, 30),
                      run_fn=lambda *a, **k: ran.append(k))
        self.assertEqual(len(ran), 1)
        done = json.load(open(auto.LEDGER_FILE))
        self.assertEqual(done["2026-12-17|18:15|1"]["status"], "success")

    def test_failure_is_recorded_as_failed(self):
        Path(self.sched).write_text(json.dumps(
            {"days": {"3": [{"t": "18:15", "c": "1", "on": True}]},
             "fb": False, "save": True}), encoding="utf-8")

        def boom(*a, **k):
            raise RuntimeError("ffmpeg died")

        with mock.patch.object(auto.notify, "notify", lambda *a, **k: True):
            auto.main(argv=[], now=datetime.datetime(2026, 12, 17, 18, 30), run_fn=boom)
        done = json.load(open(auto.LEDGER_FILE))
        self.assertEqual(done["2026-12-17|18:15|1"]["status"], "failed")
        self.assertIn("ffmpeg", done["2026-12-17|18:15|1"]["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
