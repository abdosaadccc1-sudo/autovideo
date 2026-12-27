"""حذف ميديا إنستجرام: تقرير كامل، dry-run افتراضي، ومفيش حذف من غير --yes.

الخطوة القديمة فشلت من غير أي دليل (لا كود خطأ ولا نتيجة لكل فيديو)، فالاختبارات
دي بتثبّت إن كل نتيجة بتتسجل بالكامل وإن الـdry-run مابيبعتش أي طلب.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.publish import instagram as ig


CFG = {"fb_page_token": "TOK", "ig_user_id": "1789001"}


class Resp:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {}

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, delete_resp=None, get_resp=None):
        self.delete_resp = delete_resp or Resp(200, {"success": True})
        self.get_resp = get_resp or Resp(200, {"data": []})
        self.deletes = []
        self.gets = []

    def delete(self, url, params=None, timeout=None):
        self.deletes.append((url, params))
        if isinstance(self.delete_resp, Exception):
            raise self.delete_resp
        return self.delete_resp

    def get(self, url, params=None, timeout=None):
        self.gets.append((url, params))
        return self.get_resp


class DeleteMediaTests(unittest.TestCase):
    def test_dry_run_sends_nothing_and_reports_every_id(self):
        http = FakeHttp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = ig.delete_media(["1", "2"], cfg=CFG, http=http, log=print)
        self.assertEqual(http.deletes, [], "dry-run مابيبعتش أي طلب حذف")
        self.assertTrue(rep["dry_run"])
        self.assertEqual([r["media_id"] for r in rep["results"]], ["1", "2"])
        self.assertTrue(all(r["ok"] for r in rep["results"]))
        self.assertIn("IG DELETE dry-run: 1", out.getvalue())

    def test_failure_records_the_full_error_body(self):
        body = {"error": {"code": 100, "type": "OAuthException",
                          "message": "Unsupported delete request", "error_subcode": 33,
                          "error_user_title": "تعذر الحذف",
                          "error_user_msg": "المنشور مش متاح للحذف", "fbtrace_id": "AbC"}}
        http = FakeHttp(delete_resp=Resp(400, body))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = ig.delete_media(["9"], cfg=CFG, http=http, dry_run=False, log=print)
        rec = rep["results"][0]
        self.assertFalse(rec["ok"])
        self.assertEqual(rec["status_code"], 400)
        self.assertEqual(rec["code"], 100)
        self.assertEqual(rec["error_type"], "OAuthException")
        self.assertEqual(rec["subcode"], 33)
        self.assertEqual(rec["message"], "Unsupported delete request")
        self.assertEqual(rec["user_msg"], "المنشور مش متاح للحذف")
        self.assertEqual(rec["fbtrace_id"], "AbC")
        self.assertTrue(rec["at"])
        text = out.getvalue()
        self.assertIn("code=100", text)
        self.assertIn("subcode=33", text)
        self.assertIn("Unsupported delete request", text)

    def test_success_is_recorded_with_status(self):
        http = FakeHttp(delete_resp=Resp(200, {"success": True}))
        rep = ig.delete_media(["7"], cfg=CFG, http=http, dry_run=False, log=lambda *_: None)
        self.assertTrue(rep["results"][0]["ok"])
        self.assertEqual(rep["results"][0]["status_code"], 200)
        self.assertEqual(len(http.deletes), 1)

    def test_exception_is_recorded_not_raised(self):
        http = FakeHttp(delete_resp=RuntimeError("connection reset"))
        rep = ig.delete_media(["8"], cfg=CFG, http=http, dry_run=False, log=lambda *_: None)
        rec = rep["results"][0]
        self.assertFalse(rec["ok"])
        self.assertIn("connection reset", rec["message"])

    def test_missing_token_fails_loudly_instead_of_silently(self):
        http = FakeHttp()
        rep = ig.delete_media(["5"], cfg={}, http=http, dry_run=False, log=lambda *_: None)
        self.assertFalse(rep["results"][0]["ok"])
        self.assertIn("no page token", rep["results"][0]["message"])
        self.assertEqual(http.deletes, [])

    def test_report_file_is_json(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "sub", "report.json")
            rep = ig.delete_media(["1"], cfg=CFG, http=FakeHttp(), log=lambda *_: None)
            ig.write_report(rep, path)
            with open(path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["results"][0]["media_id"], "1")
        finally:
            shutil.rmtree(d, ignore_errors=True)


class ListMediaTests(unittest.TestCase):
    def test_plays_and_play_errors_are_kept_per_item(self):
        http = FakeHttp()
        media = {"data": [{"id": "m1", "timestamp": "2026-12-26T10:00:00+0000",
                           "permalink": "https://instagram.com/p/1"},
                          {"id": "m2", "timestamp": "2026-12-20T10:00:00+0000"}]}
        plays = {"data": [{"name": "plays", "values": [{"value": 0}]}]}

        class Http:
            def get(self, url, params=None, timeout=None):
                if url.endswith("/media"):
                    return Resp(200, media)
                return Resp(200, plays)

        items = ig.list_media(cfg=CFG, http=Http(), log=lambda *_: None)
        self.assertEqual([i["id"] for i in items], ["m1", "m2"])
        self.assertEqual(items[0]["plays"], 0)
        self.assertIsNone(items[0]["plays_error"])

    def test_since_drops_older_items(self):
        media = {"data": [{"id": "new", "timestamp": "2026-12-26T10:00:00+0000"},
                          {"id": "old", "timestamp": "2026-12-01T10:00:00+0000"}]}

        class Http:
            def get(self, url, params=None, timeout=None):
                if url.endswith("/media"):
                    return Resp(200, media)
                return Resp(200, {"data": [{"name": "plays", "values": [{"value": 3}]}]})

        items = ig.list_media(cfg=CFG, since="2026-12-25", http=Http(), log=lambda *_: None)
        self.assertEqual([i["id"] for i in items], ["new"])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_cli_is_dry_run_by_default_and_writes_a_report(self):
        report = os.path.join(self.dir, "r.json")
        http = FakeHttp()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ig.main(["--ids", "11,12", "--report", report])
        self.assertEqual(rc, 0)
        with open(report, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertTrue(saved["dry_run"])
        self.assertEqual(len(saved["results"]), 2)
        self.assertIn("IG DELETE REPORT:", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class ImportWithoutPillowTests(unittest.TestCase):
    """أدوات الحذف والمعاينة لازم تشتغل من غير Pillow.

    الاستيراد القديم كان في أول الملف: `from autovideo.state import save`، وده
    بيسحب media/video → media/captions → PIL. تشغيل ig-preview وقع بـ
    ModuleNotFoundError: No module named 'PIL' قبل أي سطر. الاستيراد بقى متأخر.
    """

    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _run(self, code):
        return subprocess.check_output([sys.executable, "-c", code], cwd=self.ROOT,
                                       text=True, stderr=subprocess.STDOUT)

    def test_import_works_with_pillow_blocked(self):
        out = self._run("import sys; sys.modules['PIL']=None; "
                        "import autovideo.publish.instagram as m; "
                        "print('delete', callable(m.delete_media), 'cli', callable(m.main))")
        self.assertIn("delete True cli True", out)

    def test_the_cli_help_runs_with_pillow_blocked(self):
        out = self._run("import sys, runpy; sys.modules['PIL']=None; "
                        "sys.argv=['x','--help']; "
                        "runpy.run_module('autovideo.publish.instagram', run_name='__main__')")
        self.assertIn("dry-run", out)


class MediaListReportTests(unittest.TestCase):
    """تقرير المعاينة لازم يحمل id ووقت وكابشن ونوع لكل منشور، من غير insights."""

    def _http(self, media):
        class Http:
            def __init__(self):
                self.calls = []

            def get(self, url, params=None, timeout=None):
                self.calls.append(url)
                if url.endswith("/media"):
                    return Resp(200, media)
                return Resp(400, {"error": {"code": 10, "type": "OAuthException",
                                            "message": "no insights"}})

        return Http()

    def test_list_without_plays_makes_no_insights_call(self):
        media = {"data": [{"id": "m1", "media_type": "VIDEO",
                           "media_product_type": "REELS",
                           "timestamp": "2026-12-26T10:00:00+0000",
                           "permalink": "https://instagram.com/p/1",
                           "caption": "أول سطر\nباقي الكابشن"}]}
        http = self._http(media)
        items = ig.list_media(cfg=CFG, http=http, with_plays=False, log=lambda *_: None)
        self.assertEqual([i["id"] for i in items], ["m1"])
        self.assertEqual(items[0]["plays_error"], "not requested")
        self.assertFalse(any("/insights" in c for c in http.calls),
                         "الـlist مابيلمسش insights خالص")

    def test_report_rows_carry_id_time_caption_and_type(self):
        rows = ig.media_rows([{"id": "m1", "timestamp": "2026-12-26T10:00:00+0000",
                               "media_type": "CAROUSEL_ALBUM", "media_product_type": "FEED",
                               "caption_head": "عنوان", "permalink": "u"}])
        self.assertEqual(rows[0]["id"], "m1")
        self.assertEqual(rows[0]["media_type"], "CAROUSEL_ALBUM")
        self.assertEqual(rows[0]["caption_head"], "عنوان")
        self.assertIn("timestamp", rows[0])

    def test_caption_head_is_the_first_line_and_short(self):
        self.assertEqual(ig._caption_head("سطر أول\nسطر تاني"), "سطر أول")
        self.assertEqual(ig._caption_head(None), "")
        self.assertLessEqual(len(ig._caption_head("x" * 300)), 80)
