#!/usr/bin/env python3
"""panel/server.py: المسارات وخدمة الواجهة."""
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

from autovideo import history, state
from autovideo.panel import jobs, server


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.ui = os.path.join(d, "ui.html")
        Path(self.ui).write_text("<html>واجهتي</html>", encoding="utf-8")
        self.adhkar_ui = os.path.join(d, "adhkar_ui.html")
        Path(self.adhkar_ui).write_text("<html>أذكاري</html>", encoding="utf-8")
        self._orig = (server.UI_HTML, server.ADHKAR_UI_HTML, server.LOG_FILE,
                      state.STATE_FILE, history.HIST_FILE)
        server.UI_HTML = self.ui
        server.ADHKAR_UI_HTML = self.adhkar_ui
        server.LOG_FILE = os.path.join(d, "panel.log")
        state.STATE_FILE = os.path.join(d, "state.json")
        history.HIST_FILE = os.path.join(d, "history.json")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        (server.UI_HTML, server.ADHKAR_UI_HTML, server.LOG_FILE,
         state.STATE_FILE, history.HIST_FILE) = self._orig
        self.tmp.cleanup()

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.read()

    def _post(self, path, obj):
        req = urllib.request.Request(self.base + path,
                                     data=json.dumps(obj).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())

    def test_serves_his_ui_unchanged(self):
        code, body = self._get("/")
        self.assertEqual(code, 200)
        self.assertEqual(body.decode("utf-8"), "<html>واجهتي</html>")

    def test_serves_his_adhkar_ui_unchanged(self):
        _, body = self._get("/adhkar")
        self.assertEqual(body.decode("utf-8"), "<html>أذكاري</html>")

    def test_status_is_idle_without_a_job(self):
        _, body = self._get("/api/status")
        self.assertEqual(json.loads(body)["result"], "idle")

    def test_history_lists_newest_first(self):
        Path(history.HIST_FILE).write_text(json.dumps(
            [{"title": "أول"}, {"title": "تاني"}], ensure_ascii=False), encoding="utf-8")
        _, body = self._get("/api/history")
        items = json.loads(body)["items"]
        self.assertEqual([x["title"] for x in items], ["تاني", "أول"])

    def test_log_is_served(self):
        Path(server.LOG_FILE).write_text("سطر\n", encoding="utf-8")
        _, body = self._get("/api/log")
        self.assertIn("سطر", body.decode("utf-8"))

    def test_unknown_route_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)

    def test_every_old_route_is_served_now(self):
        self.assertEqual(sorted(server.NOT_PORTED_GET), [])
        self.assertEqual(sorted(server.NOT_PORTED_POST), [])

    def test_schedule_round_trip(self):
        sched = os.path.join(self.tmp.name, "schedule.json")
        with mock.patch.object(server.video_schedule, "SCHED_FILE", sched), \
             mock.patch.object(server.video_schedule, "apply_cron",
                               lambda cfg, runner=None, base=None: []):
            _, body = self._post("/api/sched_set",
                                 {"days": {"0": {"on": True, "h": 21, "m": 30, "mins": 4}}})
            self.assertTrue(body["ok"])
            _, body = self._get("/api/sched_get")
        saved = json.loads(body)
        self.assertTrue(saved["days"]["0"]["on"])
        self.assertEqual(saved["days"]["0"]["h"], 21)
        self.assertEqual(saved["days"]["0"]["mins"], 4.0)

    def test_bad_schedule_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post("/api/sched_set", {"days": {"0": {"h": 99, "m": 0}}})
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
