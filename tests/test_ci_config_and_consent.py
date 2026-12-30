#!/usr/bin/env python3
"""أسرار مفردة فوق config.json، وأمر واحد لتوكن يوتيوب."""
import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import ci_config
from autovideo.publish import yt_consent

SECRET = "SECRET-VALUE-4242"


class OverrideTests(unittest.TestCase):
    def test_only_the_secrets_that_are_set_win(self):
        cfg = {"yt_client_id": "old-id", "yt_refresh_token": "old-token",
               "minutes": 5}
        env = {"YT_REFRESH_TOKEN": SECRET, "FB_PAGE_TOKEN": ""}
        logs = []
        out, applied = ci_config.merge(cfg, env=env, log=logs.append)
        self.assertEqual(out["yt_refresh_token"], SECRET)
        self.assertEqual(out["yt_client_id"], "old-id", "السرّ الفاضي مايمسحش")
        self.assertEqual(out["minutes"], 5)
        self.assertEqual(applied, ["YT_REFRESH_TOKEN"])
        self.assertIn("YT_REFRESH_TOKEN", logs[0])
        self.assertNotIn(SECRET, "\n".join(logs), "القيمة ماتتطبعش")

    def test_no_secrets_changes_nothing(self):
        cfg = {"yt_client_id": "old"}
        out, applied = ci_config.merge(cfg, env={}, log=lambda m: None)
        self.assertEqual(out, cfg)
        self.assertEqual(applied, [])

    def test_cf_account_secret_cannot_override_deployment_account(self):
        cfg = {"cf_account": "known-deployment-account"}
        logs = []
        out, applied = ci_config.merge(
            cfg, env={"CF_ACCOUNT_ID": "different-account"},
            log=logs.append)
        self.assertEqual(out["cf_account"], "known-deployment-account")
        self.assertEqual(applied, [])
        self.assertTrue(any("differs" in line for line in logs))
        self.assertNotIn("different-account", "\n".join(logs))

    def test_matching_cf_account_secret_is_safe(self):
        cfg = {"cf_account": "same-account"}
        out, applied = ci_config.merge(
            cfg, env={"CF_ACCOUNT_ID": "same-account"}, log=lambda m: None)
        self.assertEqual(out["cf_account"], "same-account")
        self.assertEqual(applied, ["CF_ACCOUNT_ID"])

    def test_the_gemini_key_has_two_secret_names_in_order(self):
        # الاسم القياسي الأول، وبعده الاسم اللي اتكتب فعلًا في جيت هاب مرة.
        names = [n for n, k in ci_config.OVERRIDES if k == "gemini_key"]
        self.assertEqual(names, ["GEMINI_API_KEY", "GEMINIAPIKEY"])
        cfg = {"gemini_key": "from-config"}
        out, applied = ci_config.merge(cfg, env={"GEMINIAPIKEY": SECRET},
                                       log=lambda m: None)
        self.assertEqual(out["gemini_key"], SECRET)
        self.assertEqual(applied, ["GEMINIAPIKEY"])

    def test_the_standard_name_wins_over_the_typo_one(self):
        cfg = {}
        env = {"GEMINI_API_KEY": "good-name", "GEMINIAPIKEY": "typo-name"}
        out, _applied = ci_config.merge(cfg, env=env, log=lambda m: None)
        self.assertEqual(out["gemini_key"], "good-name")

    def test_every_expected_key_has_a_secret_name(self):
        keys = {k for _, k in ci_config.OVERRIDES}
        for key in ("yt_refresh_token", "yt_client_id", "yt_client_secret",
                    "fb_page_token", "fb_page_id", "ig_user_id",
                    "yt_redirect_uri"):
            self.assertIn(key, keys)

    def test_main_rewrites_the_config_file(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "config.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"yt_client_id": "old", "minutes": 5}, f)
        from autovideo import config as cfg_mod
        orig = cfg_mod.BASE
        cfg_mod.BASE = tmp.name
        try:
            with mock.patch.dict(os.environ, {"FB_PAGE_ID": SECRET}, clear=False):
                rc = ci_config.main()
        finally:
            cfg_mod.BASE = orig
        self.assertEqual(rc, 0)
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["fb_page_id"], SECRET)
        self.assertEqual(saved["yt_client_id"], "old")
        self.assertEqual(saved["minutes"], 5)


class ConsentTests(unittest.TestCase):
    def test_the_url_carries_the_three_scopes_and_offline_access(self):
        url = yt_consent.consent_url("cid", "http://localhost:8080")
        self.assertIn("youtube.upload", url)
        self.assertIn("youtube.readonly", url)
        self.assertIn("youtube.force-ssl", url)
        self.assertIn("access_type=offline", url)
        self.assertIn("redirect_uri=http", url)

    def test_the_exchange_returns_the_refresh_token(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"refresh_token": "1//new-token"}'
        token, err = yt_consent.exchange("cid", "cs", "code-1",
                                        "http://localhost:8080",
                                        http=lambda req, timeout=None: Resp())
        self.assertEqual(token, "1//new-token")
        self.assertEqual(err, "")

    def test_a_failed_exchange_says_why(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"error": "invalid_grant", "error_description": "Bad code"}'
        token, err = yt_consent.exchange("cid", "cs", "bad", "http://localhost:8080",
                                        http=lambda req, timeout=None: Resp())
        self.assertEqual(token, "")
        self.assertIn("Bad code", err)

    def test_the_command_prints_only_the_token_on_the_last_line(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        from autovideo import config as cfg_mod
        orig = cfg_mod.CFG
        cfg_mod.CFG = {"yt_client_id": "cid", "yt_client_secret": "cs"}
        try:
            with mock.patch.object(yt_consent, "exchange",
                                   lambda *a, **k: ("1//printed", "")), \
                 mock.patch("sys.stdout") as out:
                rc = yt_consent.main(["--code", "abc"])
        finally:
            cfg_mod.CFG = orig
        self.assertEqual(rc, 0)
        text = "".join(str(c.args[0]) for c in out.write.call_args_list
                       if c.args and isinstance(c.args[0], str))
        self.assertEqual(text.strip().splitlines()[-1], "1//printed")

    def test_a_missing_client_id_is_a_clear_error(self):
        from autovideo import config as cfg_mod
        orig = cfg_mod.CFG
        cfg_mod.CFG = {}
        try:
            with mock.patch("sys.stdout"):
                rc = yt_consent.main(["--code", "abc"])
        finally:
            cfg_mod.CFG = orig
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
