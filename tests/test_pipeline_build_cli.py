"""The two-phase prep workflow must fail if the script gate stops before rendering."""
import os
import unittest
from unittest import mock

from autovideo.pipeline import build


class PrepBuildCliTests(unittest.TestCase):
    def test_script_only_result_fails_in_prep_mode(self):
        with mock.patch.dict(os.environ, {
            "AV_STAGE": "prep", "GITHUB_EVENT_NAME": "workflow_dispatch"
        }), mock.patch.object(build, "main", return_value="SCRIPT"):
            self.assertEqual(build.cli(), 1)

    def test_already_published_early_success_fails_in_prep_mode(self):
        with mock.patch.dict(os.environ, {
            "AV_STAGE": "prep", "GITHUB_EVENT_NAME": "workflow_dispatch"
        }), mock.patch.object(build, "main", return_value="SUCCESS"):
            self.assertEqual(build.cli(), 1)

    def test_manual_script_review_mode_remains_nonfatal(self):
        with mock.patch.dict(os.environ, {
            "AV_STAGE": "full", "GITHUB_EVENT_NAME": "workflow_dispatch"
        }), mock.patch.object(build, "main", return_value="SCRIPT"):
            self.assertEqual(build.cli(), 0)


if __name__ == "__main__":
    unittest.main()
