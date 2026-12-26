#!/usr/bin/env python3
"""apply-patch: تطبيق diff على main من Actions من غير متصفح."""
import os
import unittest

import helpers  # noqa: F401

import yaml

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(BASE, ".github", "workflows", "apply-patch.yml")


class ApplyPatchWorkflowTests(unittest.TestCase):
    def setUp(self):
        with open(PATH, encoding="utf-8") as f:
            self.text = f.read()
        self.doc = yaml.safe_load(self.text)

    def test_it_is_dispatch_only_with_the_three_inputs(self):
        trigger = self.doc[True]["workflow_dispatch"]
        self.assertEqual(set(trigger["inputs"]), {"patch_b64", "message", "branch"})
        self.assertTrue(trigger["inputs"]["patch_b64"]["required"])
        # فاضي = main، فالتشغيل العادي مالوش مدخلات إجبارية زيادة
        self.assertEqual(trigger["inputs"]["branch"]["default"], "main")

    def test_it_can_write_to_main_and_shares_the_state_queue(self):
        self.assertEqual(self.doc["permissions"], {"contents": "write"})
        group = self.doc["concurrency"]["group"]
        # main بيفضل على نفس طابور الحالة عشان ما يتزاحمش مع تشغيلات الفيديو
        self.assertIn("autovideo-state", group)
        self.assertIn("inputs.branch", group)

    def test_it_checks_out_and_pushes_the_requested_branch(self):
        steps = {s.get("name"): s for s in self.doc["jobs"]["apply"]["steps"]}
        checkout = steps["Checkout the branch"]["with"]
        self.assertIn("inputs.branch", str(checkout["ref"]))
        push = steps["Commit and push"]["run"]
        self.assertIn('"HEAD:$TARGET_BRANCH"', push)

    def test_it_applies_index_then_falls_back_to_three_way(self):
        self.assertIn("git apply --index", self.text)
        self.assertIn("git apply -3 --index", self.text)
        self.assertIn("git apply --check", self.text)

    def test_it_fails_without_committing_when_the_patch_does_not_apply(self):
        apply_step = [s for s in self.doc["jobs"]["apply"]["steps"]
                      if s.get("name") == "Apply the patch"][0]["run"]
        self.assertIn("exit 1", apply_step)
        self.assertLess(apply_step.index("exit 1"), apply_step.index("git status"))
        self.assertIn("/tmp/check.err", apply_step)

    def test_it_refuses_empty_and_oversized_patches(self):
        self.assertIn("60000", self.text)
        validate = [s for s in self.doc["jobs"]["apply"]["steps"]
                    if s.get("name") == "Validate the patch input"][0]["run"]
        self.assertIn("patch_b64 is empty", validate)
        self.assertIn("over the 60000 limit", validate)

    def test_it_pushes_by_branch_and_retries_like_the_state_commit(self):
        self.assertIn('git push origin "HEAD:$TARGET_BRANCH"', self.text)
        self.assertIn('git fetch origin "$TARGET_BRANCH"', self.text)
        self.assertIn('git rebase "origin/$TARGET_BRANCH"', self.text)
        self.assertIn('git reset --hard "origin/$TARGET_BRANCH"', self.text)

    def test_the_summary_carries_the_commit_sha(self):
        self.assertIn("GITHUB_STEP_SUMMARY", self.text)
        self.assertIn("APPLIED SHA: $sha", self.text)
        self.assertIn('echo "- commit: $sha"', self.text)


if __name__ == "__main__":
    unittest.main()
