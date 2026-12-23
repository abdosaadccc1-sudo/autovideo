#!/usr/bin/env python3
"""الموافقة على يوتيوب من Actions: فحص نوع العميل، رابط، وكود بيطلع توكن."""
import os
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import config as cfg_mod
from autovideo.publish import yt_consent

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Resp:
    def __init__(self, body=b"", status=200):
        self._body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body


class _HTTPError(Exception):
    def __init__(self, code, body=b""):
        self.code = code
        self._body = body

    def read(self):
        return self._body


class ProbeTests(unittest.TestCase):
    def test_an_installed_client_accepts_a_loopback_redirect(self):
        def fake(req, timeout=None):
            if "localhost" in req.full_url:
                return _Resp(b"<html>consent</html>", 200)
            raise _HTTPError(400, b"Error 400: redirect_uri_mismatch")
        results = yt_consent.probe("cid", http=fake)
        kind, redirect = yt_consent.classify(results)
        self.assertIn("installed", kind)
        self.assertIn("localhost", redirect)

    def test_a_web_client_rejects_every_loopback_redirect(self):
        def fake(req, timeout=None):
            raise _HTTPError(400, b"Error 400: redirect_uri_mismatch")
        results = yt_consent.probe("cid", http=fake)
        kind, redirect = yt_consent.classify(results)
        self.assertIn("web application", kind)
        self.assertEqual(redirect, "")
        self.assertTrue(all(i["error"] == "redirect_uri_mismatch" for i in results))

    def test_the_probe_never_sends_a_secret(self):
        seen = []

        def fake(req, timeout=None):
            seen.append(req.full_url)
            return _Resp(b"ok", 200)
        yt_consent.probe("cid", http=fake)
        for url in seen:
            self.assertNotIn("client_secret", url)
            self.assertNotIn("secret", url.lower())

    def test_the_probe_mode_prints_the_type_and_the_redirect(self):
        orig = cfg_mod.CFG
        cfg_mod.CFG = {"yt_client_id": "cid", "yt_client_secret": "cs"}
        try:
            with mock.patch.object(yt_consent, "probe",
                                   lambda *a, **k: [{"redirect": "http://localhost:8080",
                                                     "status": 200, "error": "", "ok": True}]), \
                 mock.patch("sys.stdout") as out:
                rc = yt_consent.main(["--probe"])
        finally:
            cfg_mod.CFG = orig
        text = "".join(str(c.args[0]) for c in out.write.call_args_list
                       if c.args and isinstance(c.args[0], str))
        self.assertEqual(rc, 0)
        self.assertIn("CLIENT TYPE: installed", text)
        self.assertIn("REDIRECT TO USE: http://localhost:8080", text)


class UrlAndCodeTests(unittest.TestCase):
    def setUp(self):
        self._orig = cfg_mod.CFG
        cfg_mod.CFG = {"yt_client_id": "cid", "yt_client_secret": "cs"}

    def tearDown(self):
        cfg_mod.CFG = self._orig

    def test_url_mode_prints_only_the_url(self):
        with mock.patch("sys.stdout") as out:
            rc = yt_consent.main(["--url"])
        text = "".join(str(c.args[0]) for c in out.write.call_args_list
                       if c.args and isinstance(c.args[0], str))
        self.assertEqual(rc, 0)
        self.assertTrue(text.strip().startswith("https://accounts.google.com/o/oauth2/v2/auth?"))
        self.assertNotIn("cs", text.replace("scopes", ""), "السرّ مايتطبعش")

    def test_code_mode_prints_the_token_alone(self):
        with mock.patch.object(yt_consent, "exchange", lambda *a, **k: ("1//tok", "")), \
             mock.patch("sys.stdout") as out:
            rc = yt_consent.main(["--code", "abc"])
        text = "".join(str(c.args[0]) for c in out.write.call_args_list
                       if c.args and isinstance(c.args[0], str))
        self.assertEqual(rc, 0)
        self.assertEqual(text.strip().splitlines()[-1], "1//tok")

    def test_a_busy_port_is_a_clear_message_not_a_traceback(self):
        with mock.patch("http.server.HTTPServer", side_effect=OSError("Address already in use")), \
             mock.patch("sys.stdout") as out:
            with self.assertRaises(SystemExit) as ctx:
                yt_consent.main([])
        self.assertEqual(ctx.exception.code, 2)
        text = "".join(str(c.args[0]) for c in out.write.call_args_list
                       if c.args and isinstance(c.args[0], str))
        self.assertIn("المنفذ", text)
        self.assertIn("--port", text)


class WorkflowTests(unittest.TestCase):
    def test_the_consent_workflow_has_the_three_modes(self):
        with open(os.path.join(BASE, ".github", "workflows", "yt-consent.yml"),
                  encoding="utf-8") as f:
            body = f.read()
        self.assertIn("workflow_dispatch", body)
        for mode in ("probe", "url", "code"):
            self.assertIn(mode, body)
        self.assertIn("autovideo.publish.yt_consent", body)
        self.assertIn("GITHUB_STEP_SUMMARY", body)


if __name__ == "__main__":
    unittest.main()
