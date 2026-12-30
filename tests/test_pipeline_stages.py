#!/usr/bin/env python3
"""الأذكار والحكم والقرآن: مجلد قابل للضبط، وكل مسار بيتشغل من غير نشر."""
import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import config
from autovideo.adhkar import auto as adhkar_auto
from autovideo.pipeline import dryrun
from autovideo.quran import auto as quran_auto

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AdhkarDirTests(unittest.TestCase):
    def test_the_configured_directory_wins(self):
        self.assertEqual(config.adhkar_dir({"adhkar_dir": "/tmp/x/adhkar"}),
                         "/tmp/x/adhkar")

    def test_the_default_works_without_a_termux_storage(self):
        # على runner مفيش ~/storage: الافتراضي لازم يكون مسار جوّه المشروع
        d = config.adhkar_dir({})
        # config.BASE الحقيقي هو اللي بيحدّد المسار. لو تست تاني سايبه متغيّر
        # (patch مابيرجّعوش) ده عيب في التست التاني، وبيبان هنا بالاسم.
        self.assertEqual(config.BASE, BASE, "config.BASE اتغيّر وسايبه تست تاني")
        self.assertTrue(d.startswith(BASE) or "storage" in d, d)
        if not os.path.isdir(os.path.expanduser("~/storage/downloads")):
            self.assertTrue(d.startswith(BASE), d)

    def test_a_missing_directory_is_created(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        target = os.path.join(tmp.name, "deep", "adhkar")
        calls = []

        def fake_runner(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0)

        with mock.patch.object(adhkar_auto, "_latest_video", lambda d, previous=None: None), \
             mock.patch.object(adhkar_auto, "get_next_dhikr_ids",
                               lambda *a, **k: ([7], "7")), \
             mock.patch.object(adhkar_auto, "LOG_FILE",
                               os.path.join(tmp.name, "adhkar.log")), \
             mock.patch.object(adhkar_auto, "STATE_FILE",
                               os.path.join(tmp.name, "state.json")):
            adhkar_auto.run(1, False, True, cfg={"adhkar_dir": target},
                            runner=fake_runner)
        self.assertTrue(os.path.isdir(target), "المجلد اتعمل")
        self.assertIn("--out", calls[0])
        self.assertEqual(calls[0][calls[0].index("--out") + 1], target)


class DryRunTests(unittest.TestCase):
    def test_every_publish_flag_is_turned_off(self):
        cfg = {"upload_youtube": True, "upload_facebook": True,
               "upload_instagram": True, "upload_tiktok": True,
               "upload_yt": True, "minutes": 5}
        out = dryrun.disable_publishing(cfg)
        for key in dryrun.PUBLISH_KEYS:
            self.assertFalse(out[key], key)
        self.assertEqual(out["minutes"], 5, "باقي الإعدادات زي ما هي")
        self.assertTrue(cfg["upload_youtube"], "الأصل مااتغيرش")

    def test_adhkar_test_run_with_dry_run_has_publishing_off(self):
        seen = {}

        def fake_run(cat, fb, save, **kw):
            seen.update({"cat": cat, "fb": fb, "save": save, **kw})

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(adhkar_auto, "run", fake_run), \
             mock.patch.object(adhkar_auto, "LOG_FILE",
                               os.path.join(tmp.name, "adhkar.log")):
            adhkar_auto.main(["--test", "1", "--dry-run"])
        self.assertEqual(seen["cat"], 1)
        cfg = seen.get("cfg") or {}
        self.assertFalse(cfg.get("upload_youtube"))
        self.assertFalse(cfg.get("upload_facebook"))

    def test_quran_dry_run_drops_the_platform_flags(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sched = {"surah": 2, "ayah": 1, "count": 2, "random": False,
                 "reciter": "mp3q:1", "days": {}, "fb": True, "yt": True,
                 "tt": True, "ig": True, "save": True}
        path = os.path.join(tmp.name, "quran_schedule.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(sched, f)
        calls = []

        def fake_runner(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0)

        with mock.patch.object(quran_auto.pick, "add_hist", lambda *a: None), \
             mock.patch.object(quran_auto.schedule, "load", lambda p=None: dict(sched)), \
             mock.patch.object(quran_auto.schedule, "save", lambda *a, **k: None), \
             mock.patch.object(quran_auto.schedule, "slot_minutes",
                               lambda *a, **k: 0), \
             mock.patch.object(quran_auto.schedule, "next_position",
                               lambda *a, **k: (2, 3, 2, 4)), \
             mock.patch.object(quran_auto, "LOCK_FILE",
                               os.path.join(tmp.name, ".quran_lock")):
            quran_auto.main(cfg_path=path, runner=fake_runner,
                            log=lambda *a: None, env={}, dry_run=True)
        self.assertTrue(calls)
        cmd = calls[0]
        for flag in ("--fb", "--yt", "--tt", "--ig"):
            self.assertNotIn(flag, cmd)
        self.assertIn("--nosave", cmd)


class WorkflowTests(unittest.TestCase):
    def _read(self, name):
        with open(os.path.join(BASE, ".github", "workflows", name), encoding="utf-8") as f:
            return f.read()

    def test_the_three_pipelines_are_dispatchable(self):
        body = self._read("pipelines.yml")
        for module in ("autovideo.adhkar.auto", "autovideo.quotes.auto",
                       "autovideo.quran.auto"):
            self.assertIn(module, body)
        self.assertIn("workflow_dispatch", body)
        self.assertIn("--dry-run", body)

    def test_the_default_adhkar_category_needs_nothing_local(self):
        body = self._read("pipelines.yml")
        self.assertIn('default: "2"', body)
        self.assertNotIn('default: "1"', body)

    # اسم ملف البناء الكامل اتغيّر في الريبو، فبندوّر على الموجود
    BUILD_NAMES = ("main.yml", "scheduled-build.yml")

    def _build_workflow(self):
        base = os.path.join(BASE, ".github", "workflows")
        for name in self.BUILD_NAMES:
            if os.path.exists(os.path.join(base, name)):
                return self._read(name)
        self.fail("مفيش ملف بناء كامل في .github/workflows: %s"
                  % sorted(os.listdir(base)))

    def test_the_full_build_workflow_is_untouched(self):
        body = self._build_workflow()
        self.assertIn("python -u -m autovideo.pipeline.build", body)
        # المقصود: التشغيل المجدول مايشغّلش مسارات adhkar/quotes/quran.
        # الأسماء الكاملة بس، لأن سطر تنزيل نص القرآن (quran_corpus) مش مسار
        # من الثلاثة دي، وكان بيوقّع الاختبار لما اتضاف.
        for module in ("autovideo.adhkar", "autovideo.quotes", "autovideo.quran"):
            self.assertNotIn(module, body)


if __name__ == "__main__":
    unittest.main()
