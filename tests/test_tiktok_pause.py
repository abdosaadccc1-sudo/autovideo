#!/usr/bin/env python3
"""تيك توك موقوف بقرار المستخدم: سطر واحد في السجل، ومن غير فشل للسلوت."""
import importlib
import os
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import tiktok_pause
from autovideo.publish import tiktok_ci


class PauseTests(unittest.TestCase):
    def setUp(self):
        tiktok_pause._logged = False

    def test_paused_prints_one_line_only(self):
        out = []
        self.assertTrue(tiktok_pause.paused(out.append))
        self.assertTrue(tiktok_pause.paused(out.append))
        self.assertEqual(out, [tiktok_pause.LINE])
        self.assertEqual(tiktok_pause.LINE, "تيك توك: موقوف بقرار المستخدم")

    def test_wanted_is_false_while_paused(self):
        self.assertFalse(tiktok_pause.wanted({"upload_tiktok": True}))
        self.assertFalse(tiktok_pause.wanted({}))

    def test_publish_commands_exit_zero_without_touching_tiktok(self):
        for cmd in ("refresh", "publish", "post", "verdict", "summary"):
            with mock.patch.object(tiktok_ci, "refresh") as refresh, \
                 mock.patch.object(tiktok_ci, "publish") as publish, \
                 mock.patch.object(tiktok_ci, "post") as post, \
                 mock.patch.object(tiktok_ci, "verdict") as verdict, \
                 mock.patch.object(tiktok_ci, "summary") as summary:
                self.assertEqual(tiktok_ci.main(["tiktok_ci", cmd]), 0)
                for m in (refresh, publish, post, verdict, summary):
                    m.assert_not_called()

    def test_env_can_resume(self):
        with mock.patch.dict(os.environ, {"AV_TIKTOK_PAUSED": "0"}):
            m = importlib.reload(tiktok_pause)
            self.assertFalse(m.paused())
            self.assertTrue(m.wanted({"upload_tiktok": True}))
        importlib.reload(tiktok_pause)
        self.assertTrue(tiktok_pause.PAUSED)


if __name__ == "__main__":
    unittest.main()
