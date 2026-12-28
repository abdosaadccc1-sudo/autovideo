#!/usr/bin/env python3
"""المسارات الصغيرة في اللوحة: الحالة، المنصات، القرآن، الأخطاء."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401

from autovideo import state
from autovideo.panel import server


class RoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (server.UI_HTML, server.ADHKAR_UI_HTML, state.STATE_FILE,
                      server.ADHKAR_LOG, server.QURAN_LOG)
        server.UI_HTML = os.path.join(self.tmp.name, "ui.html")
        Path(server.UI_HTML).write_text("<html>x</html>", encoding="utf-8")
        state.STATE_FILE = os.path.join(self.tmp.name, "state.json")
        server.ADHKAR_LOG = os.path.join(self.tmp.name, "adhkar.log")
        server.QURAN_LOG = os.path.join(self.tmp.name, "quran.log")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        (server.UI_HTML, server.ADHKAR_UI_HTML, state.STATE_FILE,
         server.ADHKAR_LOG, server.QURAN_LOG) = self._orig
        self.tmp.cleanup()

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.read()

    def _post(self, path, obj):
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def test_adhkar_job_is_idle(self):
        _, body = self._get("/api/adhkar_job")
        self.assertEqual(json.loads(body)["result"], "idle")

    def test_platforms_round_trip(self):
        cfg = os.path.join(self.tmp.name, "config.json")
        Path(cfg).write_text(json.dumps({"upload_youtube": True}), encoding="utf-8")
        with mock.patch.object(server.config, "BASE", self.tmp.name):
            _, body = self._get("/api/adhkar_platforms")
            self.assertTrue(json.loads(body)["upload_youtube"])
            self.assertFalse(json.loads(body)["upload_tiktok"])
            out = self._post("/api/adhkar_platforms", {"upload_tiktok": True})
        self.assertTrue(out["upload_tiktok"])
        self.assertTrue(json.loads(Path(cfg).read_text(encoding="utf-8"))["upload_tiktok"])

    def test_upload_status_shape(self):
        state.save({"job": {"title": "فيديو", "video_id": "abc",
                            "yt_upload_uncertain": True}})
        _, body = self._get("/api/upload_status")
        d = json.loads(body)
        self.assertTrue(d["has_job"])
        self.assertEqual(d["title"], "فيديو")
        self.assertTrue(d["platforms"]["youtube"]["done"])
        self.assertTrue(d["platforms"]["youtube"]["uncertain"])
        self.assertFalse(d["platforms"]["tiktok"]["done"])

    def test_tiktok_inbox_draft_is_not_reported_as_public_publish(self):
        state.save({"job": {"title": "فيديو", "tiktok_done": True,
                            "tiktok_draft_id": "draft_123"}})
        _, body = self._get("/api/upload_status")
        d = json.loads(body)
        tt = d["platforms"]["tiktok"]
        self.assertTrue(tt["done"], "delivery to Inbox is complete")
        self.assertEqual(tt["status"], "draft_pending_app_approval")
        self.assertEqual(tt["draft_id"], "draft_123")
        self.assertIsNone(tt["public_id"])

    def test_upload_errors_page(self):
        with mock.patch.object(server, "tail_errors", create=True):
            pass
        code, body = self._get("/upload-errors")
        self.assertEqual(code, 200)
        self.assertIn("أخطاء الرفع", body.decode("utf-8"))

    def test_quran_status_reads_the_log_tail(self):
        Path(server.QURAN_LOG).write_text("سطر أول\nسطر تاني\n", encoding="utf-8")
        _, body = self._get("/api/quran_status")
        d = json.loads(body)
        self.assertFalse(d["running"])
        self.assertIn("سطر تاني", d["log"])

    def test_quran_preview_audio_rejects_bad_names(self):
        for name in ("../etc/passwd", "other.mp3", "mp3quran_preview_read1.mp3"):
            req = self.base + "/api/quran_preview_audio?file=" + name
            try:
                self._get("/api/quran_preview_audio?file=" + name)
            except urllib.error.HTTPError as e:
                self.assertIn(e.code, (400, 404), name)

    def test_keys_route_adds_expiry(self):
        import datetime
        soon = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
        Path(os.path.join(self.tmp.name, "key_expiry.json")).write_text(
            json.dumps({"Gemini": soon}), encoding="utf-8")
        fake = {"items": [{"id": "gemini", "name": "Gemini", "state": "ok"}]}
        with mock.patch.object(server, "EXP_FILE",
                               os.path.join(self.tmp.name, "key_expiry.json")), \
             mock.patch("autovideo.keys_check.get_keys", lambda: dict(fake)):
            _, body = self._get("/api/keys")
        d = json.loads(body)
        self.assertEqual(d["items"][0]["expiry_label"], "تاريخ الانتهاء اليدوي")
        self.assertIn(d["items"][0]["days_left"], (3, 4))

    def test_key_refresh_failure_is_reported(self):
        with mock.patch("autovideo.keys_check.refresh_now",
                        lambda: {"error": "nope"}):
            try:
                self._get("/api/key_refresh")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 502)

    def test_events_page_and_feed(self):
        Path(server.events.BASE, "panel.log")
        log = os.path.join(self.tmp.name, "panel.log")
        Path(log).write_text("2026-12-17 18:00:00 RESULT: SUCCESS uploaded\n", encoding="utf-8")
        with mock.patch.object(server.events, "BASE", self.tmp.name):
            code, body = self._get("/events")
            self.assertIn("إشعارات AutoVideo", body.decode("utf-8"))
            code, feed = self._get("/feed.xml")
            self.assertIn(b"<feed", feed)
            self.assertIn("تم إنشاء الفيديو".encode("utf-8"), feed)

    def test_service_worker_is_served(self):
        _, body = self._get("/sw.js")
        self.assertIn(b"addEventListener", body)

    def test_key_expiry_round_trip(self):
        exp = os.path.join(self.tmp.name, "key_expiry.json")
        with mock.patch.object(server, "EXP_FILE", exp):
            out = self._post("/api/key_expiry", {"name": "Gemini", "date": "2026-12-31"})
            self.assertEqual(out["status"], "ok")
            self.assertEqual(json.loads(Path(exp).read_text(encoding="utf-8"))["Gemini"],
                             "2026-12-31")
            self._post("/api/key_expiry", {"name": "Gemini", "date": ""})
            self.assertEqual(json.loads(Path(exp).read_text(encoding="utf-8")), {})

    def test_key_expiry_rejects_bad_date(self):
        with mock.patch.object(server, "EXP_FILE", os.path.join(self.tmp.name, "e.json")):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post("/api/key_expiry", {"name": "Gemini", "date": "31/12/2026"})
        self.assertEqual(ctx.exception.code, 400)

    def test_adhkar_job_reports_what_it_started(self):
        class P:
            def poll(self):
                return None
        server.ADHKAR_PROC.clear()
        server.ADHKAR_PROC.update({"p": P(), "cat": 2, "dhikr": 7, "started": 1000.0})
        try:
            _, body = self._get("/api/adhkar_job")
            d = json.loads(body)
            self.assertTrue(d["running"])
            self.assertEqual((d["cat"], d["dhikr"]), (2, 7))
            self.assertGreater(d["elapsed"], 0)
        finally:
            server.ADHKAR_PROC.clear()

    def test_net_returns_a_number_or_none(self):
        _, body = self._get("/api/net")
        self.assertIn("mbps", json.loads(body))

    def test_first_net_call_measures_synchronously(self):
        import time as _t
        server.NET.update({"mbps": None, "t": 0.0, "busy": False})
        calls = []

        def fake_measure():
            calls.append(1)
            server.NET.update({"mbps": 42.0, "t": _t.time(), "busy": False})
            return 42.0
        try:
            with mock.patch.object(server, "_net_measure", fake_measure):
                _, body = self._get("/api/net")
            self.assertEqual(json.loads(body)["mbps"], 42.0)
            self.assertEqual(len(calls), 1, "the first call must measure before answering")
        finally:
            server.NET.update({"mbps": None, "t": 0.0, "busy": False})

    def test_later_net_call_uses_the_cache_without_measuring(self):
        import time as _t
        server.NET.update({"mbps": 12.5, "t": _t.time(), "busy": False})
        calls = []
        try:
            with mock.patch.object(server, "_net_measure", lambda: calls.append(1)):
                _, body = self._get("/api/net")
            self.assertEqual(json.loads(body)["mbps"], 12.5)
            self.assertEqual(calls, [])
        finally:
            server.NET.update({"mbps": None, "t": 0.0, "busy": False})

    def test_quran_stop_without_a_job_is_ok(self):
        self.assertTrue(self._post("/api/quran_stop", {})["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
