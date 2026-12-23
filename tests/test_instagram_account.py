#!/usr/bin/env python3
"""حساب إنستجرام بيتقرا من الصفحة وقت النشر: ربط حساب جديد = شغل على فيسبوك بس.

الحالة اللي بيمنعها: حساب إنستجرام متقيّد، وig_user_id متخزّن في الإعدادات،
فتغيير الحساب محتاج تعديل كود.
"""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import deliver as deliver_mod
from autovideo.publish import instagram as IG


class _Resp:
    def __init__(self, payload=None, code=200):
        self._payload = payload or {}
        self.status_code = code
        self.ok = 200 <= code < 300
        self.text = ""

    def json(self):
        return self._payload


class _Http:
    def __init__(self, payload=None, code=200):
        self.payload = payload
        self.code = code
        self.calls = []

    def get(self, url, params=None, timeout=None, **kw):
        self.calls.append({"url": url, "params": params})
        return _Resp(self.payload, self.code)

    def post(self, *a, **k):
        raise AssertionError("ماكانش المفروض ننشر حاجة")


class ResolveTests(unittest.TestCase):
    def test_the_account_comes_from_the_page(self):
        cfg = {"fb_page_id": "page-1", "fb_page_token": "tok"}
        http = _Http({"instagram_business_account": {"id": "1789"}})
        logs = []
        account, why = IG.resolve_ig_user_id(cfg, http=http, log=logs.append)
        self.assertEqual(account, "1789")
        self.assertEqual(why, "page")
        self.assertIn("instagram_business_account", http.calls[0]["params"]["fields"])
        self.assertIn("Instagram account: 1789", "\n".join(logs))

    def test_a_pinned_override_wins(self):
        cfg = {"fb_page_id": "page-1", "fb_page_token": "tok", "ig_user_id": "pinned-9"}
        http = _Http({"instagram_business_account": {"id": "1789"}})
        account, why = IG.resolve_ig_user_id(cfg, http=http, log=lambda *a: None)
        self.assertEqual(account, "pinned-9")
        self.assertEqual(why, "pinned")
        self.assertEqual(http.calls, [], "التثبيت اليدوي مايسألش فيسبوك أصلًا")

    def test_a_page_with_no_linked_account_returns_nothing(self):
        cfg = {"fb_page_id": "page-1", "fb_page_token": "tok"}
        account, why = IG.resolve_ig_user_id(cfg, http=_Http({}), log=lambda *a: None)
        self.assertEqual(account, "")
        self.assertIn("no Instagram account linked", why)

    def test_a_failed_lookup_is_reported_not_crashed(self):
        class Boom:
            def get(self, *a, **k):
                raise RuntimeError("network down")
        account, why = IG.resolve_ig_user_id(
            {"fb_page_id": "p", "fb_page_token": "t"}, http=Boom(), log=lambda *a: None)
        self.assertEqual(account, "")
        self.assertIn("lookup failed", why)


class SkipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.video = os.path.join(self.tmp.name, "final.mp4")
        with open(self.video, "wb") as f:
            f.write(b"x" * 20000)
        self.cfg = {"fb_page_id": "page-1", "fb_page_token": "tok"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_linked_account_skips_instead_of_failing(self):
        job = {}
        with self.assertRaises(IG.InstagramSkipped) as ctx:
            IG.deliver(job, self.video, {"job": job}, self.cfg,
                       http=_Http({}), sleep_fn=lambda s: None)
        self.assertIn("no Instagram account linked", str(ctx.exception))

    def test_the_job_still_finishes_when_instagram_has_no_account(self):
        job = {"title": "عنوان"}
        required = {"ig": True}
        notes = []
        state = {"job": job}

        def upload_fn(job, final, st, cfg, **kw):
            return IG.deliver(job, final, st, cfg, http=_Http({}),
                              sleep_fn=lambda s: None, **kw)

        result = deliver_mod.ig_deliver(job, required, self.video, state, self.cfg,
                                        save=lambda s: None,
                                        notify_fn=notes.append,
                                        upload_fn=upload_fn,
                                        caption_fn=lambda j: "كابشن")
        self.assertEqual(result, "skipped")
        self.assertFalse(required.get("ig"), "إنستجرام مش مطلوب لما الصفحة ملهاش حساب")
        self.assertEqual(job.get("required_uploads"), {"ig": False})


if __name__ == "__main__":
    unittest.main()
