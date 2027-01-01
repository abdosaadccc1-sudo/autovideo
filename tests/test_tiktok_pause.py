#!/usr/bin/env python3
"""مسودات تيك توك مفعلة افتراضيًا، والإيقاف صريح فقط."""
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

    def test_drafts_are_enabled_by_default(self):
        self.assertFalse(tiktok_pause.PAUSED)
        self.assertFalse(tiktok_pause.paused())
        self.assertTrue(tiktok_pause.wanted({"upload_tiktok": True}))
        self.assertFalse(tiktok_pause.wanted({}))

    def test_explicit_pause_skips_publish_commands(self):
        with mock.patch.dict(os.environ, {"AV_TIKTOK_PAUSED": "1"}):
            m = importlib.reload(tiktok_pause)
            out = []
            self.assertTrue(m.paused(out.append))
            self.assertTrue(m.paused(out.append))
            self.assertEqual(out, [m.LINE])
            self.assertFalse(m.wanted({"upload_tiktok": True}))
            for cmd in ("refresh", "publish", "post", "verdict", "summary"):
                with mock.patch.object(tiktok_ci, "refresh") as refresh, \
                     mock.patch.object(tiktok_ci, "publish") as publish, \
                     mock.patch.object(tiktok_ci, "post") as post, \
                     mock.patch.object(tiktok_ci, "verdict") as verdict, \
                     mock.patch.object(tiktok_ci, "summary") as summary:
                    self.assertEqual(tiktok_ci.main(["tiktok_ci", cmd]), 0)
                    for fn in (refresh, publish, post, verdict, summary):
                        fn.assert_not_called()
        importlib.reload(tiktok_pause)
        self.assertFalse(tiktok_pause.PAUSED)


if __name__ == "__main__":
    unittest.main()
