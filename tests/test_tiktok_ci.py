"""TikTok scheduled delivery is inbox-draft only and never runs during prep."""
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from autovideo.publish import tiktok_ci


class TikTokDraftTests(unittest.TestCase):
    def test_prep_mode_defers_publish_command_without_spawning_uploader(self):
        with mock.patch.dict(os.environ, {"AV_STAGE": "prep"}), \
             mock.patch.object(tiktok_ci, "say"), \
             mock.patch.object(tiktok_ci, "result") as save_result, \
             mock.patch.object(tiktok_ci, "_scope") as scope, \
             mock.patch.object(tiktok_ci.subprocess, "run") as run:
            self.assertEqual(tiktok_ci.publish("/tmp/final.mp4", wait=1, gap=0), 0)
        run.assert_not_called()
        scope.assert_not_called()
        save_result.assert_called_once_with(
            stage="publish", ok=True, skipped=True,
            why="prep mode; draft deferred until scheduled publish")

    def test_publish_is_always_inbox_draft_even_if_scope_has_video_publish(self):
        with tempfile.TemporaryDirectory() as root:
            video = os.path.join(root, "final.mp4")
            token = os.path.join(root, "token.json")
            with open(video, "wb") as f:
                f.write(b"video")
            with open(token, "w", encoding="utf-8") as f:
                f.write("{}")
            with mock.patch.dict(os.environ, {"AV_STAGE": "full", "TIKTOK_DIRECT_POST": "1"}), \
                 mock.patch.object(tiktok_ci, "ROOT", root), \
                 mock.patch.object(tiktok_ci, "TOKEN", token), \
                 mock.patch.object(tiktok_ci, "CLI", os.path.join(root, "tiktok_cli.py")), \
                 mock.patch.object(tiktok_ci, "_fresh", return_value=SimpleNamespace(reason=lambda _p: "")), \
                 mock.patch.object(tiktok_ci, "_scope", return_value="video.publish") as scope, \
                 mock.patch.object(tiktok_ci, "caption", return_value="caption"), \
                 mock.patch.object(tiktok_ci, "post_status", return_value={"status": "PUBLISH_COMPLETE"}), \
                 mock.patch.object(tiktok_ci, "say"), \
                 mock.patch.object(tiktok_ci, "result") as save_result, \
                 mock.patch.object(tiktok_ci.subprocess, "run", return_value=SimpleNamespace(
                     returncode=0, stdout="publish_id: draft-123", stderr="")) as run:
                self.assertEqual(tiktok_ci.publish(video, wait=1, gap=0), 0)
            scope.assert_not_called()
            child_env = run.call_args.kwargs["env"]
            self.assertNotIn("TIKTOK_DIRECT_POST", child_env)
            save_result.assert_called_once_with(
                stage="publish", ok=True, publish_id="draft-123", mode="draft",
                status="PUBLISH_COMPLETE", post_ids=None, fail_reason=None,
                status_error=None)


if __name__ == "__main__":
    unittest.main()
