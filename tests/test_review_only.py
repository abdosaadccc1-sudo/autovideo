#!/usr/bin/env python3
"""script/review_only.py: مراجعة سكربت موجود، وسطر نتيجة الـworkflow بيقراه."""
import json
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT  # noqa: F401  (بيظبط sys.path)

from autovideo.script import review_only


def _job(scenes=("مشهد أول", "مشهد تاني")):
    return {"topic": "موضوع", "title": "عنوان",
            "scenes": [{"narration": t} for t in scenes]}


class LoadJobTests(unittest.TestCase):
    def _write(self, payload):
        fh = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                        encoding="utf-8")
        json.dump(payload, fh, ensure_ascii=False)
        fh.close()
        self.addCleanup(Path(fh.name).unlink)
        return fh.name

    def test_reads_the_job_out_of_a_state_file(self):
        path = self._write({"job": _job(), "run": {"id": 1}})
        self.assertEqual(review_only.load_job(path)["title"], "عنوان")

    def test_reads_a_bare_job_file(self):
        path = self._write(_job())
        self.assertEqual(len(review_only.load_job(path)["scenes"]), 2)

    def test_a_state_without_scenes_is_an_error(self):
        path = self._write({"job": None})
        with self.assertRaises(SystemExit):
            review_only.load_job(path)


class AnsweredByTests(unittest.TestCase):
    def test_reads_the_provider_and_the_claim_count(self):
        text = ("REVIEW: primary gave no real audit (1 claim(s) for 296 words) - next provider\n"
                "REVIEW: 14 claim(s) for 296 words - answered by cloudflare (cloudflare)\n")
        self.assertEqual(review_only.answered_by(text), ("cloudflare", 14))

    def test_nothing_answered(self):
        text = ("REVIEW: no provider returned a usable audit (tried: primary, cloudflare, groq)\n")
        self.assertEqual(review_only.answered_by(text), ("", 0))


class SummariseTests(unittest.TestCase):
    def test_a_real_audit_with_no_edits(self):
        line = review_only.summarise(
            ["a b"], ["a b"], "",
            "REVIEW: 9 claim(s) for 2 words - answered by gemini-3.5-flash-lite (primary)", 3)
        self.assertIn("audited=yes", line)
        self.assertIn("provider=primary", line)
        self.assertIn("edits=0", line)
        self.assertIn("floor=3", line)

    def test_a_skipped_audit_is_not_audited_even_with_a_provider_line(self):
        line = review_only.summarise(
            ["a b"], ["a b"], "no usable response",
            "REVIEW: 1 claim(s) for 2 words - answered by gemini-3.5-flash-lite (primary)", 3)
        self.assertIn("audited=no", line)

    def test_rewritten_scenes_are_counted_as_edits(self):
        line = review_only.summarise(
            ["a b", "c d"], ["a b", "c e"], "",
            "REVIEW: 9 claim(s) for 4 words - answered by groq (groq)", 3)
        self.assertIn("edits=1", line)
        self.assertIn("provider=groq", line)


if __name__ == "__main__":
    unittest.main(verbosity=2)
