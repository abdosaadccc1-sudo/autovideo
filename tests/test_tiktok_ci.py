"""TikTok delivery must happen once, at publish time, never during prep."""
import os
import unittest
from unittest import mock

from autovideo.publish import tiktok_ci


class TikTokPrepTests(unittest.TestCase):
    def test_prep_mode_defers_inbox_draft_without_spawning_uploader(self):
        with mock.patch.dict(os.environ, {"AV_STAGE": "prep"}), \
             mock.patch.object(tiktok_ci, "say") as say, \
             mock.patch.object(tiktok_ci, "result") as save_result, \
             mock.patch.object(tiktok_ci.subprocess, "run") as run:
            self.assertEqual(tiktok_ci.post("/tmp/final.mp4"), 0)
        run.assert_not_called()
        save_result.assert_called_once_with(
            stage="post", ok=True, skipped=True,
            why="prep mode; draft deferred until scheduled publish")
        say.assert_called_once()

    def test_publish_mode_keeps_draft_path_available(self):
        self.assertIn('env.pop("TIKTOK_DIRECT_POST", None)',
                      tiktok_ci.post.__code__.co_consts[0] if False else
                      open(tiktok_ci.__file__, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
