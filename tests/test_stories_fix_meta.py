"""Regression tests for the published-story metadata repair CLI."""
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autovideo.stories import fix_meta


class FixMetaCoverPathTests(unittest.TestCase):
    def test_base64_cover_does_not_replace_result_mapping(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            video = root / "episode.mp4"
            video.write_bytes(b"video")
            cover_b64 = root / "cover.b64"
            cover_b64.write_text(base64.b64encode(b"fake-image-bytes").decode("ascii"), encoding="ascii")
            with patch.object(fix_meta, "check_cover", side_effect=lambda path: path) as checked:
                with patch.object(fix_meta, "update_youtube", return_value=True) as yt:
                    rc = fix_meta.main([
                        "--mp4", str(video),
                        "--title", "أصحاب الأخدود | حكايات النور",
                        "--lead", "قصة أصحاب الأخدود من صحيح مسلم",
                        "--yt-id", "video-id",
                        "--cover-b64", str(cover_b64),
                        "--platforms", "youtube",
                    ])
            self.assertEqual(rc, 0)
            checked.assert_called_once()
            yt.assert_called_once()
            self.assertEqual(Path(checked.call_args.args[0]).read_bytes(), b"fake-image-bytes")


if __name__ == "__main__":
    unittest.main()
