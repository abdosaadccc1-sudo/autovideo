#!/usr/bin/env python3
"""Gitleaks: الفحص بالأنماط، المحرك لو موجود، والمفتاح ما بيتطبعش أبدًا.

المفاتيح الوهمية هنا بتتبني من أجزاء وقت التشغيل، عشان الملف نفسه ما يبقاش
فيه مفتاح شكله حقيقي يتلقط في فحص لاحق.
"""
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.script import gitleaks_scan

AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
PRIVATE_BLOCK = "-----BEGIN " + "RSA PRIVATE KEY-----"


def quiet(*a, **k):
    pass


class FilesCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def write(self, name, text, mode="w"):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
        with open(path, mode) as fh:
            fh.write(text)
        return path


class MaskTests(unittest.TestCase):
    def test_the_mask_keeps_four_characters_and_the_length(self):
        self.assertEqual(gitleaks_scan.mask("AKIAIOSFODNN7EXAMPLE"),
                         "AKIA…(20 حرف)")

    def test_an_empty_secret_masks_to_nothing(self):
        self.assertEqual(gitleaks_scan.mask(""), "")

    def test_a_short_secret_is_not_printed(self):
        self.assertEqual(gitleaks_scan.mask("ab"), "…(2 حرف)")


class BuiltinScanTests(FilesCase):
    def test_an_aws_key_is_found_and_masked(self):
        path = self.write("cfg.py", 'KEY = "%s"\n' % AWS_KEY)
        findings = gitleaks_scan.builtin_scan(self.root, files=[path], log=quiet)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule"], "aws-access-key")
        self.assertEqual(findings[0]["line"], 1)
        self.assertNotIn(AWS_KEY, findings[0]["masked"])

    def test_a_private_key_block_is_found(self):
        path = self.write("id.txt", PRIVATE_BLOCK + "\n")
        findings = gitleaks_scan.builtin_scan(self.root, files=[path], log=quiet)
        self.assertEqual([f["rule"] for f in findings], ["private-key-block"])

    def test_a_clean_file_has_no_findings(self):
        path = self.write("ok.py", "print('hello')\n")
        self.assertEqual(gitleaks_scan.builtin_scan(self.root, files=[path], log=quiet), [])

    def test_a_binary_file_is_skipped(self):
        path = self.write("blob.bin", b"\x00\x01" + AWS_KEY.encode(), mode="wb")
        self.assertEqual(gitleaks_scan.builtin_scan(self.root, files=[path], log=quiet), [])

    def test_the_line_number_is_right(self):
        path = self.write("cfg.py", "a = 1\nb = 2\nKEY = '%s'\n" % AWS_KEY)
        findings = gitleaks_scan.builtin_scan(self.root, files=[path], log=quiet)
        self.assertEqual(findings[0]["line"], 3)


class ScanTests(FilesCase):
    class Done:
        def __init__(self, code, stdout):
            self.returncode = code
            self.stdout = stdout

    def test_the_binary_report_is_read(self):
        report = json.dumps([{"File": "a.py", "StartLine": 4,
                              "RuleID": "generic-api-key", "Secret": AWS_KEY}])
        result = gitleaks_scan.scan(self.root, use_binary=True,
                                    runner=lambda cmd: self.Done(1, report), log=quiet)
        self.assertEqual(result["tool"], "gitleaks")
        self.assertFalse(result["clean"])
        self.assertEqual(result["findings"][0]["file"], "a.py")
        self.assertEqual(result["findings"][0]["line"], 4)
        self.assertNotIn(AWS_KEY, result["findings"][0]["masked"])

    def test_a_clean_binary_report_is_clean(self):
        result = gitleaks_scan.scan(self.root, use_binary=True,
                                    runner=lambda cmd: self.Done(0, "[]"), log=quiet)
        self.assertTrue(result["clean"])
        self.assertEqual(result["findings"], [])

    def test_a_broken_binary_falls_back_to_the_local_scan(self):
        path = self.write("cfg.py", 'KEY = "%s"\n' % AWS_KEY)
        result = gitleaks_scan.scan(self.root, use_binary=True,
                                    runner=lambda cmd: self.Done(3, ""),
                                    files=[path], log=quiet)
        self.assertEqual(result["tool"], "builtin")
        self.assertFalse(result["clean"])

    def test_a_broken_report_falls_back_to_the_local_scan(self):
        path = self.write("cfg.py", 'KEY = "%s"\n' % AWS_KEY)
        result = gitleaks_scan.scan(self.root, use_binary=True,
                                    runner=lambda cmd: self.Done(0, "not json"),
                                    files=[path], log=quiet)
        self.assertEqual(result["tool"], "builtin")
        self.assertEqual(len(result["findings"]), 1)


if __name__ == "__main__":
    unittest.main()
