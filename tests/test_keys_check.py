#!/usr/bin/env python3
"""فحص المفاتيح: بيقول المفاتيح موجودة ولا لأ والنداء نجح ولا لأ، من غير قيم.

الحالة اللي بيمنعها: تشغيل أخضر بيقول "تم" ومفيش منصة اتنشر عليها، ومحدش
عارف المفتاح الناقص اسمه إيه ولا إنه ناقص أصلاً.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import keys_check

SECRET = "SUPER-SECRET-VALUE-9931"


def _item(platform, state, msg):
    return {"id": platform, "platform": platform, "name": platform,
            "state": state, "msg": msg}


def _fakes(states=None):
    states = states or {}
    out = {}
    for platform in keys_check.PLATFORMS:
        state, msg = states.get(platform, ("missing", "مش موجود"))
        out[platform] = (lambda p, s, m: (lambda cfg: _item(p, s, m)))(platform, state, msg)
    return out


class CredsReportTests(unittest.TestCase):
    def test_present_and_missing_are_names_only(self):
        cfg = {"yt_client_id": SECRET, "yt_client_secret": SECRET,
               "yt_refresh_token": SECRET, "fb_page_id": SECRET,
               "page_token": SECRET, "ig_user_id": SECRET,
               "gemini_key": SECRET, "pixabay_key": SECRET,
               "cf_token": SECRET, "cf_account": SECRET}
        creds = keys_check.creds_report(cfg)
        self.assertEqual(creds["youtube"]["missing"], [])
        self.assertEqual(creds["facebook"]["missing"], [])
        # page_token اسم بديل لـfb_page_token
        self.assertIn("fb_page_token", creds["facebook"]["present"])
        # إنستجرام محتاج كمان توكن Drive لرفع الريل
        self.assertEqual(creds["instagram"]["missing"], ["drive_refresh_token"])
        self.assertNotIn(SECRET, json.dumps(creds))

    def test_a_platform_with_nothing_configured_lists_all_its_keys(self):
        creds = keys_check.creds_report({})
        self.assertEqual(creds["youtube"]["present"], [])
        self.assertEqual(sorted(creds["youtube"]["missing"]),
                         ["yt_client_id", "yt_client_secret", "yt_refresh_token"])
        self.assertEqual(sorted(creds["cloudflare"]["missing"]),
                         ["cf_account", "cf_token"])


class MainTests(unittest.TestCase):
    def _run(self, cfg, states=None, argv=None):
        out = io.StringIO()
        with mock.patch.object(keys_check, "_read_config", lambda: cfg), \
             mock.patch.dict(keys_check.CHECK_FUNCS, _fakes(states)):
            with contextlib.redirect_stdout(out):
                code = keys_check.main(argv or [])
        return code, out.getvalue()

    def test_prints_presence_and_live_state_without_any_value(self):
        cfg = {"yt_client_id": SECRET, "yt_client_secret": SECRET,
               "yt_refresh_token": SECRET, "gemini_key": SECRET}
        code, text = self._run(cfg, {"youtube": ("ok", "الاتصال ناجح — القناة: قناتي"),
                                     "gemini": ("ok", "الاتصال ناجح")})
        self.assertEqual(code, 0)
        self.assertIn("KEY CHECK youtube: creds 3/3 present, live ok", text)
        self.assertIn("KEY CHECK facebook: creds 0/2 present, "
                      "missing fb_page_id, fb_page_token, live missing", text)
        self.assertIn("KEY CHECK SUMMARY:", text)
        self.assertIn("youtube=ok", text)
        self.assertIn("facebook=missing", text)
        self.assertNotIn(SECRET, text)

    def test_a_summary_file_gets_the_table(self):
        cfg = {"yt_client_id": SECRET, "yt_client_secret": SECRET,
               "yt_refresh_token": SECRET}
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "summary.md")
        try:
            code, text = self._run(cfg, {"youtube": ("ok", "الاتصال ناجح")},
                                   ["--summary", path])
            self.assertEqual(code, 0)
            with open(path, encoding="utf-8") as f:
                body = f.read()
        finally:
            if os.path.exists(path):
                os.remove(path)
            os.rmdir(tmp)
        self.assertIn("Can this repo publish?", body)
        self.assertIn("| youtube | 3/3 | ok |", body)
        self.assertIn("facebook: no", body)
        self.assertNotIn(SECRET, body)

    def test_an_unreadable_config_is_a_clear_failure(self):
        out = io.StringIO()
        with mock.patch.object(keys_check, "_read_config",
                               side_effect=ValueError("config.json تالف")):
            with contextlib.redirect_stdout(out):
                code = keys_check.main([])
        self.assertEqual(code, 2)
        self.assertIn("KEY CHECK", out.getvalue())

    def test_the_module_runs_from_the_command_line(self):
        # السطر اللي الـworkflow بيشغله لازم يوصل لـmain، زي build
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "autovideo", "keys_check.py")
        with open(path, encoding="utf-8") as f:
            self.assertIn('if __name__ == "__main__":', f.read())


if __name__ == "__main__":
    unittest.main()
