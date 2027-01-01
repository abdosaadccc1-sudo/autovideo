#!/usr/bin/env python3
"""quran/video.py: تجميع الفيديو والنشر."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo.quran import video

DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SURAH = {"data": {"name": "سورة البقرة",
                  "ayahs": [{"numberInSurah": i, "text": "نص الآية %d" % i} for i in range(1, 8)]}}


class Resp:
    def __init__(self, payload):
        self._p = payload
    def json(self):
        return self._p


class AssTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_ayah_ass_has_three_dialogues(self):
        p = os.path.join(self.tmp.name, "a.ass")
        video.make_ass("نص", "سورة", 3, p, 5.0, "Amiri")
        body = Path(p).read_text(encoding="utf-8")
        self.assertIn("PlayResX: 1280", body)
        self.assertEqual(body.count("Dialogue:"), 3)
        self.assertIn("آية 3", body)
        self.assertIn("0:00:05.00", body)

    def test_note_ass_has_no_diacritics_only_text(self):
        p = os.path.join(self.tmp.name, "n.ass")
        video.note_ass(p, 7.5, "Amiri")
        body = Path(p).read_text(encoding="utf-8")
        self.assertIn("Style: note", body)
        self.assertNotIn("1", body.split("[Events]")[1].replace("0", ""))  # الأرقام اتشالت

    def test_end_timestamp(self):
        self.assertEqual(video._end(3725.5), "1:02:05.50")


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.work = os.path.join(d, "work")
        self.save = os.path.join(d, "movies")
        os.makedirs(self.work, exist_ok=True)
        self.bg_video = os.path.join(self.work, "bg_v1.mp4")
        Path(self.bg_video).write_bytes(b"v" * 100)
        self.font = DEJAVU if os.path.exists(DEJAVU) else None

    def tearDown(self):
        self.tmp.cleanup()

    def _runner(self, cmd, **kw):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, stdout="3.0\n", stderr="")
        Path(cmd[-1]).write_bytes(b"x" * 200)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def _patch(self, uploads=None):
        calls = {"fb": [], "yt": [], "tt": [], "ig": []}
        def fb(p, t, d): calls["fb"].append(t); return uploads.get("fb", True) if uploads else True
        def yt(p, t, d): calls["yt"].append(t); return uploads.get("yt", True) if uploads else True
        def tt(p, d): calls["tt"].append(d); return uploads.get("tt", True) if uploads else True
        def ig(p, t, c): calls["ig"].append(c); return uploads.get("ig", True) if uploads else True
        return calls, {"fb": fb, "yt": yt, "tt": tt, "ig": ig}

    def _build(self, flags, uploads=None, cfg=None):
        calls, ups = self._patch(uploads)
        with mock.patch.object(video.mp3quran, "validate_range",
                               lambda rec, s, a1, a2: ({"id": 1, "reciter": "قارئ",
                                                        "rewaya": "حفص", "server": "https://s/",
                                                        "reciter_id": 9}, {i: (0.0, 3.0) for i in range(1, 8)})), \
             mock.patch.object(video.mp3quran, "clip_ayah",
                               lambda item, s, n, timing, work: self._mp3(n, work)), \
             mock.patch.object(video.quran_bg, "pick",
                               lambda cfg, count, work, asset_callback=None: [(self.bg_video, "video")] * count), \
             mock.patch.object(video, "get", lambda url, opener=None: json.dumps(SURAH).encode()), \
             mock.patch.object(video.media_licenses, "new_video_id", lambda: "abc123"), \
             mock.patch.object(video.media_licenses, "record_asset", lambda i, a: True), \
             mock.patch.object(video.media_licenses, "finalize_video", lambda i, m: m), \
             mock.patch.object(video.quran_text, "build_description", lambda *a: "وصف"), \
             mock.patch.object(video.quran_text, "short_description", lambda *a: "تيك توك"), \
             mock.patch.object(video.quran_text, "ig_caption", lambda *a: "انستا"), \
             mock.patch.object(video.pick, "add_hist", lambda *a: None), \
             mock.patch.object(video.notify, "notify", lambda *a, **k: True), \
             mock.patch.object(video, "_record_history", lambda rec, path=None: None):
            return video.build(2, 1, 3, "mp3q:1", flags, cfg=cfg or {},
                               runner=self._runner, log=lambda m: None, font_path=self.font,
                               work=self.work, save_dir=self.save, uploaders=ups), calls

    def _mp3(self, n, work):
        p = os.path.join(work, "clip%d.mp3" % n)
        Path(p).write_bytes(b"m" * 100)
        return p

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_builds_and_saves_without_publishing(self):
        r, calls = self._build([])
        self.assertEqual(r["exit"], 0)
        self.assertTrue(os.path.exists(r["out"]))
        self.assertTrue(r["out"].startswith(self.save))
        self.assertEqual(calls, {"fb": [], "yt": [], "tt": [], "ig": []})

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_publishes_to_the_requested_platforms(self):
        # تيك توك موقوف بقرار المستخدم، فبنفكّ الوقفة هنا عشان نتأكد إن مسار
        # الرفع نفسه لسه متوصّل صح.
        with mock.patch.object(video.tiktok_pause, "paused", lambda log=None: False):
            r, calls = self._build(["--fb", "--yt", "--tt", "--ig"])
        self.assertEqual(r["exit"], 0)
        self.assertEqual(len(calls["fb"]), 1)
        self.assertEqual(len(calls["yt"]), 1)
        self.assertEqual(calls["tt"], ["تيك توك"])
        self.assertEqual(calls["ig"], ["انستا"])

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_paused_tiktok_is_not_attempted_and_not_counted(self):
        # الإيقاف الصريح فقط: --tt بيتشال قبل أي محاولة.
        from autovideo import tiktok_pause
        self.assertFalse(tiktok_pause.PAUSED)
        with mock.patch.object(video.tiktok_pause, "paused", lambda log=None: True):
            r, calls = self._build(["--fb", "--yt", "--tt"])
        self.assertEqual(r["exit"], 0)
        self.assertEqual(calls["tt"], [])
        self.assertEqual(len(calls["fb"]), 1)
        self.assertEqual(len(calls["yt"]), 1)

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_all_uploads_failing_exits_two_and_keeps_the_file(self):
        r, _ = self._build(["--fb"], uploads={"fb": False})
        self.assertEqual(r["exit"], 2)
        self.assertTrue(os.path.exists(r["out"]))

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_long_video_drops_instagram(self):
        def slow(cmd, **kw):
            if cmd[0] == "ffprobe":
                return subprocess.CompletedProcess(cmd, 0, stdout="75.0\n", stderr="")
            Path(cmd[-1]).write_bytes(b"x" * 200)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        calls, ups = self._patch()
        with mock.patch.object(video.mp3quran, "validate_range",
                               lambda *a: ({"id": 1, "reciter": "ق", "rewaya": "حفص",
                                            "server": "https://s/", "reciter_id": 9},
                                           {1: (0.0, 3.0)})), \
             mock.patch.object(video.mp3quran, "clip_ayah", lambda i, s, n, t, w: self._mp3(n, w)), \
             mock.patch.object(video.quran_bg, "pick", lambda *a, **k: [(self.bg_video, "video")]), \
             mock.patch.object(video, "get", lambda url, opener=None: json.dumps(SURAH).encode()), \
             mock.patch.object(video.media_licenses, "new_video_id", lambda: "abc"), \
             mock.patch.object(video.media_licenses, "record_asset", lambda i, a: True), \
             mock.patch.object(video.media_licenses, "finalize_video", lambda i, m: m), \
             mock.patch.object(video.quran_text, "build_description", lambda *a: "و"), \
             mock.patch.object(video.quran_text, "short_description", lambda *a: "ت"), \
             mock.patch.object(video.quran_text, "ig_caption", lambda *a: "ا"), \
             mock.patch.object(video.pick, "add_hist", lambda *a: None), \
             mock.patch.object(video.notify, "notify", lambda *a, **k: True), \
             mock.patch.object(video, "_record_history", lambda rec, path=None: None):
            video.build(2, 1, 1, "mp3q:1", ["--ig"], cfg={}, runner=slow,
                        log=lambda m: None, font_path=self.font, work=self.work,
                        save_dir=self.save, uploaders=ups)
        self.assertEqual(calls["ig"], [])

    @unittest.skipUnless(os.path.exists(DEJAVU), "no local font")
    def test_too_many_ayat_is_rejected(self):
        with self.assertRaises(SystemExit):
            video.build(2, 1, 20, "mp3q:1", [], cfg={}, runner=self._runner,
                        log=lambda m: None, font_path=self.font, work=self.work,
                        save_dir=self.save)


if __name__ == "__main__":
    unittest.main(verbosity=2)
