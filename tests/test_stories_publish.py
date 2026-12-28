import unittest
from unittest.mock import patch

from autovideo.stories import publish


class StoryThumbnailPublishTests(unittest.TestCase):
    def test_generated_cover_is_uploaded_after_video_id_exists(self):
        status = {}
        with patch("autovideo.publish.youtube.upload_youtube", return_value="video123") as upload, \
             patch("autovideo.publish.youtube.set_thumbnail", return_value=True) as thumb:
            result = publish.publish_episode(
                "episode.mp4", "قصة اختبار", cfg={"yt_refresh_token": "present"},
                cover_path="cover.jpg", thumbnail_status=status, log=lambda *_: None)
        self.assertEqual(result, "video123")
        upload.assert_called_once()
        thumb.assert_called_once()
        self.assertEqual(thumb.call_args.args[1], "video123")
        self.assertEqual(thumb.call_args.args[2](None), "cover.jpg")
        self.assertEqual(status, {"attempted": True, "uploaded": True})

    def test_thumbnail_failure_does_not_repeat_or_fail_video_upload(self):
        status = {}
        with patch("autovideo.publish.youtube.upload_youtube", return_value="video123") as upload, \
             patch("autovideo.publish.youtube.set_thumbnail", return_value=False):
            result = publish.publish_episode(
                "episode.mp4", "قصة اختبار", cfg={"yt_refresh_token": "present"},
                cover_path="cover.jpg", thumbnail_status=status, log=lambda *_: None)
        self.assertEqual(result, "video123")
        upload.assert_called_once()
        self.assertEqual(status, {"attempted": True, "uploaded": False})

    def test_no_cover_keeps_youtube_default_and_does_not_call_thumbnail_api(self):
        status = {}
        with patch("autovideo.publish.youtube.upload_youtube", return_value="video123"), \
             patch("autovideo.publish.youtube.set_thumbnail") as thumb:
            result = publish.publish_episode(
                "episode.mp4", "قصة اختبار", cfg={"yt_refresh_token": "present"},
                thumbnail_status=status, log=lambda *_: None)
        self.assertEqual(result, "video123")
        thumb.assert_not_called()
        self.assertEqual(status, {"attempted": False, "uploaded": False})


if __name__ == "__main__":
    unittest.main()
