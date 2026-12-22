import ast
import json
import os
import tempfile
import time
import unittest
from pathlib import Path


SOURCE = Path(__file__).parent.parent / "auto_video_candidate.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))

selected = [
    node for node in TREE.body
    if isinstance(node, ast.FunctionDef)
    and node.name in ("hist_load", "hist_add")
]

if {node.name for node in selected} != {"hist_load", "hist_add"}:
    raise RuntimeError("Could not locate history functions")

module = ast.Module(body=selected, type_ignores=[])
code = compile(module, str(SOURCE), "exec")


class HistoryRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ns = {
            "os": os,
            "json": json,
            "time": time,
            "HIST": str(self.root / "history.json"),
            "CUSTOM_CFG": {
                "upload_yt": True,
                "upload_facebook": False,
                "upload_tiktok": False,
            },
            "print": lambda *a, **k: None,
        }
        exec(code, self.ns)

    def tearDown(self):
        self.tmp.cleanup()

    def job(self):
        return {
            "topic": "test topic",
            "title": "test title",
            "video_id": "video123",
            "hist_id": 12345,
            "history_pending": True,
            "scenes": [{"narration": "test"}],
        }

    def test_history_save_success(self):
        job = self.job()
        self.assertTrue(self.ns["hist_add"](job))
        data = self.ns["hist_load"]()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 12345)

    def test_retry_same_id_does_not_duplicate(self):
        job = self.job()
        self.assertTrue(self.ns["hist_add"](job))
        self.assertTrue(self.ns["hist_add"](job))
        self.assertEqual(len(self.ns["hist_load"]()), 1)

    def test_corrupt_history_is_not_treated_as_empty(self):
        Path(self.ns["HIST"]).write_text("{broken", encoding="utf-8")
        job = self.job()
        self.assertFalse(self.ns["hist_add"](job))
        self.assertEqual(
            Path(self.ns["HIST"]).read_text(encoding="utf-8"),
            "{broken"
        )
        self.assertTrue(job["history_pending"])

    def test_write_failure_keeps_pending_flag(self):
        self.ns["HIST"] = str(self.root / "missing" / "history.json")
        job = self.job()
        self.assertFalse(self.ns["hist_add"](job))
        self.assertTrue(job["history_pending"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
