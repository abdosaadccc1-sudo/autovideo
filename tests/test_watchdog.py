"""Static safety checks for the alert-only schedule watchdog."""
from pathlib import Path
import unittest


WATCHDOG = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "watchdog.yml"


class WatchdogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WATCHDOG.read_text(encoding="utf-8")

    def test_counts_completed_successes_and_active_runs_as_disjoint_sets(self):
        self.assertIn('and .status == "completed" and .conclusion == "success"', self.source)
        self.assertIn('and .status == "completed" and .conclusion != "success"', self.source)
        self.assertIn('main_total=$((main_success + main_active))', self.source)
        self.assertIn('pipeline_total=$((pipeline_success + pipeline_active))', self.source)
        self.assertNotIn('main_recent + main_active', self.source)
        self.assertNotIn('pipeline_recent + pipeline_active', self.source)

    def test_any_completed_failure_triggers_an_alert(self):
        self.assertIn('fromJSON(steps.check.outputs.main_failed) > 0', self.source)
        self.assertIn('fromJSON(steps.check.outputs.pipeline_failed) > 0', self.source)

    def test_watchdog_never_dispatches_a_publishing_workflow(self):
        self.assertNotIn('gh workflow run', self.source)
        self.assertIn('actions: read', self.source)
        self.assertIn('Alert - scheduled activity is missing', self.source)
        healthy = next(line for line in self.source.splitlines() if line.startswith("        if: fromJSON(steps.check.outputs.main_total) >= 1"))
        self.assertIn("main_failed) == 0", healthy)
        self.assertIn("pipeline_failed) == 0", healthy)


if __name__ == "__main__":
    unittest.main()
