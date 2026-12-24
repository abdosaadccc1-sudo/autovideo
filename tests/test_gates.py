#!/usr/bin/env python3
"""بوابتين قبل النشر: فيديو قصير = فشل، واقتباسات شرعية بلا مصدر = وقفة بشرية."""
import contextlib
import io
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import keys_check
from autovideo.errors import PermanentError
from autovideo.pipeline import build, length


class AcceptShareTests(unittest.TestCase):
    def _run(self, total, target, cfg=None):
        buf = io.StringIO()
        with mock.patch.object(length, "audio_total", lambda job, work: total), \
                contextlib.redirect_stdout(buf):
            ok = length.check_accept({"scenes": []}, "/tmp", target, cfg or {})
        return ok, buf.getvalue()

    def test_a_narration_above_the_floor_passes(self):
        ok, out = self._run(95.0, 100.0)
        self.assertTrue(ok)
        self.assertIn("LENGTH accept", out)

    def test_a_short_narration_fails_and_names_both_numbers(self):
        with self.assertRaises(PermanentError) as ctx:
            self._run(60.0, 100.0)
        msg = str(ctx.exception)
        self.assertIn("60", msg)
        self.assertIn("100", msg)
        # الحد الأدنى الشغّال دلوقتي 80% (DEFAULT_ACCEPT_SHARE في length.py)،
        # والاختبار كان متوقع 90%؛ بنختبر اللي بيشتغل فعلاً.
        self.assertIn("80%", msg)

    def test_a_long_narration_fails_with_both_numbers(self):
        # السقف بيتحرس قبل الدمج كمان: 120s على هدف 100s = 120% > 110%.
        with self.assertRaises(PermanentError) as ctx:
            self._run(120.0, 100.0)
        msg = str(ctx.exception)
        self.assertIn("120", msg)
        self.assertIn("100", msg)
        self.assertIn("110%", msg)

    def test_the_opt_out_allows_a_short_video_and_says_so(self):
        ok, out = self._run(60.0, 100.0, {"allow_short_video": True})
        self.assertTrue(ok)
        self.assertIn("allow_short_video", out)

    def test_the_floor_is_configurable(self):
        ok, _out = self._run(80.0, 100.0, {"length_accept_share": 0.75})
        self.assertTrue(ok)
        with self.assertRaises(PermanentError):
            self._run(80.0, 100.0, {"length_accept_share": 0.95})

    def test_no_target_is_not_a_failure(self):
        ok, _out = self._run(10.0, 0.0)
        self.assertTrue(ok)


class ScriptGateTests(unittest.TestCase):
    def _job(self, sentences):
        return {"title": "عنوان", "scenes": [{"narration": s} for s in sentences]}

    def test_more_than_two_unsourced_citations_stops_the_build(self):
        job = self._job(["قال رسول الله ﷺ كذا.",
                         "قال النبي ﷺ كذا وكذا.",
                         "قال تعالى ﴿إن الله يحب الصابرين﴾."])
        saved = []
        buf = io.StringIO()
        with mock.patch.object(build.review, "review_text", lambda j: "نص"), \
                mock.patch.object(build.review, "write", lambda j: "/tmp/x.md"), \
                contextlib.redirect_stdout(buf):
            gated = build.script_gate(job, {}, {"job": job}, saved.append)
        self.assertTrue(gated)
        self.assertIn("SCRIPT GATE: 3 unsourced citations", buf.getvalue())
        self.assertTrue(job.get("script_gate_shown"))
        self.assertTrue(saved, "الحالة لازم تتحفظ عشان المهمة تفضل قابلة للاستكمال")

    def test_two_or_fewer_citations_pass(self):
        job = self._job(["قال رسول الله ﷺ كذا.", "مشهد عادي عن الصحراء."])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(build.script_gate(job, {}, {}, lambda s: None))
        self.assertFalse(job.get("script_gate_shown"))

    def test_the_gate_keeps_refusing_until_a_human_approves(self):
        job = self._job(["قال رسول الله ﷺ كذا.", "قال النبي ﷺ كذا.",
                         "قال تعالى ﴿إن الله يحب الصابرين﴾."])
        buf = io.StringIO()
        with mock.patch.object(build.review, "review_text", lambda j: "ن"), \
                mock.patch.object(build.review, "write", lambda j: "/tmp/x.md"), \
                contextlib.redirect_stdout(buf):
            self.assertTrue(build.script_gate(job, {}, {}, lambda s: None))
            self.assertTrue(build.script_gate(job, {}, {}, lambda s: None),
                            "التشغيل اللي بعده مايمرّش: البوابة بتفضل مقفولة")
            self.assertTrue(build.script_gate(job, {}, {}, lambda s: None))
        self.assertIn("every run refuses", buf.getvalue())

    def test_a_recorded_approval_lets_the_job_through(self):
        job = self._job(["قال رسول الله ﷺ كذا.", "قال النبي ﷺ كذا.",
                         "قال تعالى ﴿إن الله يحب الصابرين﴾."])
        job["script_gate_approved"] = {"at": "2026-12-24T13:00:00"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertFalse(build.script_gate(job, {}, {}, lambda s: None))
        self.assertIn("approved by hand", buf.getvalue())

    def test_the_approval_is_dropped_once_the_script_passes(self):
        job = self._job(["مشهد عادي عن الصحراء."])
        job["script_gate_approved"] = {"at": "2026-12-24T13:00:00"}
        saved = []
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(build.script_gate(job, {}, {"job": job}, saved.append))
        self.assertNotIn("script_gate_approved", job)
        self.assertTrue(saved)

    def test_a_cited_hadith_is_not_counted(self):
        job = self._job(["قال رسول الله ﷺ كذا، رواه البخاري."])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(build.script_gate(job, {}, {}, lambda s: None))


class ExpiryTests(unittest.TestCase):
    def test_days_left_is_computed_from_the_platform_stamp(self):
        now = 1_700_000_000.0
        result = {"items": [{"id": "page_token", "platform": "page_token",
                             "token_expires": now + 3 * 86400,
                             "data_access_expires": now + 40 * 86400}]}
        lines = keys_check.expiry_lines(result, now=now)
        self.assertTrue(any("facebook" in x and "3.0 days" in x and "renew soon" in x
                            for x in lines), lines)
        self.assertTrue(any("instagram" in x and "40.0 days" in x and "ok" in x
                            for x in lines), lines)
        self.assertTrue(any("youtube" in x and "no fixed expiry" in x for x in lines))
        self.assertTrue(any("drive" in x and "no fixed expiry" in x for x in lines))

    def test_a_missing_stamp_says_so_instead_of_guessing(self):
        lines = keys_check.expiry_lines({"items": [{"id": "page_token"}]})
        self.assertTrue(any("no expiry reported" in x for x in lines), lines)


if __name__ == "__main__":
    unittest.main()
