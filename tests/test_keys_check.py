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

    def test_a_rejected_key_fails_the_check(self):
        # الفحص كان بيطبع "bad" ويرجع 0، فالـworkflow يعدّي أخضر ومفتاح ميت.
        cfg = {"gemini_key": SECRET}
        code, text = self._run(cfg, {"youtube": ("ok", "تمام"),
                                     "gemini": ("bad", "مفتاح Gemini غير صالح")})
        self.assertEqual(code, 1)
        self.assertIn("KEY CHECK SUMMARY:", text)
        self.assertIn("gemini=bad", text)
        self.assertIn("::error::", text)

    def test_an_offline_platform_does_not_fail_the_check(self):
        # الشبكة بتقع: مش سبب لتحويل الفحص الأسبوعي لأحمر.
        cfg = {"gemini_key": SECRET}
        code, _text = self._run(cfg, {"youtube": ("ok", "تمام"),
                                      "gemini": ("offline", "تعذر الاتصال")})
        self.assertEqual(code, 0)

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


class _Resp:
    def __init__(self, code, content=b"", ctype="application/json", text=""):
        self.status_code = code
        self.ok = 200 <= code < 300
        self.headers = {"content-type": ctype}
        self.content = content
        self.text = text


class ImageProbeTests(unittest.TestCase):
    """المفاتيح بتعدّي والصور بترجع 429/402: الفحص لازم يقول كده بالكود."""

    def _report(self, cf_code, cf_content=b"", pol_code=200,
                pol_content=b"x" * 2000, cfg=None):
        cfg = cfg or {"cf_token": SECRET, "cf_account": "acc-1"}

        def fake_post(url, headers=None, files=None, timeout=None):
            return _Resp(cf_code, cf_content,
                         "image/jpeg" if cf_content else "application/json",
                         '{"errors":[{"code":%d}]}' % cf_code)

        def fake_get(url, timeout=None):
            return _Resp(pol_code, pol_content,
                         "image/jpeg" if pol_code == 200 else "application/json")

        with mock.patch.object(keys_check.requests, "post", fake_post), \
             mock.patch.object(keys_check.requests, "get", fake_get):
            return keys_check.image_report(cfg)

    def test_a_429_from_cloudflare_is_reported_with_the_code(self):
        result = self._report(429)
        cf = [i for i in result["items"] if i["platform"].startswith("cloudflare_image")][0]
        self.assertEqual(cf["state"], "429")
        self.assertIn("429", cf["msg"])

    def test_a_402_from_pollinations_is_reported_with_the_code(self):
        result = self._report(200, b"x" * 2000, pol_code=402)
        pol = [i for i in result["items"] if i["platform"] == "pollinations"][0]
        self.assertEqual(pol["state"], "402")
        self.assertIn("402", pol["msg"])

    def test_an_image_that_arrives_is_ok_with_its_size(self):
        result = self._report(200, b"y" * 4000)
        states = {i["platform"]: i["state"] for i in result["items"]}
        self.assertEqual(states.get("cloudflare_image_1"), "ok")
        self.assertEqual(states.get("pollinations"), "ok")
        text = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(SECRET, text)

    def test_every_cloudflare_token_is_probed(self):
        cfg = {"cf_pool": [{"token": SECRET, "account": "a1"},
                           {"token": SECRET + "2", "account": "a2"}]}
        result = self._report(429, cfg=cfg)
        names = [i["platform"] for i in result["items"]]
        self.assertIn("cloudflare_image_1", names)
        self.assertIn("cloudflare_image_2", names)

    def test_main_prints_the_image_section(self):
        cfg = {"yt_client_id": SECRET, "yt_client_secret": SECRET,
               "yt_refresh_token": SECRET}
        out = io.StringIO()
        with mock.patch.object(keys_check, "_read_config", lambda: cfg), \
             mock.patch.dict(keys_check.CHECK_FUNCS, _fakes({"youtube": ("ok", "تمام")})), \
             mock.patch.object(keys_check, "image_report",
                               lambda *a, **k: {"items": [
                                   {"platform": "cloudflare_image_1", "state": "429",
                                    "msg": "HTTP 429 (الحد خلص/الطلب كتير)"},
                                   {"platform": "pollinations", "state": "402",
                                    "msg": "HTTP 402 (الدفع مطلوب)"}]}):
            with contextlib.redirect_stdout(out):
                code = keys_check.main([])
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("KEY CHECK cloudflare_image_1: live 429", text)
        self.assertIn("KEY CHECK pollinations: live 402", text)

    def test_no_images_flag_skips_the_probe(self):
        out = io.StringIO()
        with mock.patch.object(keys_check, "_read_config", lambda: {}), \
             mock.patch.dict(keys_check.CHECK_FUNCS, _fakes()), \
             mock.patch.object(keys_check, "image_report",
                               lambda *a, **k: (_ for _ in ()).throw(AssertionError("probed"))):
            with contextlib.redirect_stdout(out):
                code = keys_check.main(["--no-images"])
        self.assertEqual(code, 0)
        self.assertNotIn("KEY CHECK pollinations", out.getvalue())


if __name__ == "__main__":
    unittest.main()
