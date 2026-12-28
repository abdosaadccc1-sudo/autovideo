"""Read-only YouTube post-upload verification tests."""
import unittest

import helpers
from autovideo.publish.youtube import verify_youtube_video


class YouTubePostVerifyTests(unittest.TestCase):
    def test_verified_video_and_privacy(self):
        http = helpers.FakeRequests()
        http.get_fn = lambda url, **kw: helpers.FakeResponse(
            200, {"items": [{"status": {
                "uploadStatus": "processed", "privacyStatus": "public"}}]})
        result = verify_youtube_video({"Authorization": "Bearer test"}, "yt-1",
                                      expected_privacy="public", http=http)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["privacy_status"], "public")
        self.assertEqual([x[0] for x in http.calls], ["get"])

    def test_processing_video_is_pending_not_failed(self):
        http = helpers.FakeRequests()
        http.get_fn = lambda url, **kw: helpers.FakeResponse(
            200, {"items": [{"status": {
                "uploadStatus": "uploaded", "privacyStatus": "private"}}]})
        result = verify_youtube_video({}, "yt-2", expected_privacy="private", http=http)
        self.assertEqual(result["status"], "pending")

    def test_privacy_mismatch_is_reported_without_mutation(self):
        http = helpers.FakeRequests()
        http.get_fn = lambda url, **kw: helpers.FakeResponse(
            200, {"items": [{"status": {
                "uploadStatus": "processed", "privacyStatus": "private"}}]})
        result = verify_youtube_video({}, "yt-3", expected_privacy="public", http=http)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["reason"], "privacy_mismatch")
        self.assertEqual([x[0] for x in http.calls], ["get"])

    def test_api_error_becomes_unknown_and_never_raises(self):
        http = helpers.FakeRequests()
        http.get_fn = lambda url, **kw: helpers.FakeResponse(503, text="offline")
        result = verify_youtube_video({}, "yt-4", http=http)
        self.assertEqual(result, {"status": "unknown", "reason": "HTTPError"})

    def test_missing_video_is_unknown(self):
        http = helpers.FakeRequests()
        http.get_fn = lambda url, **kw: helpers.FakeResponse(200, {"items": []})
        result = verify_youtube_video({}, "yt-5", http=http)
        self.assertEqual(result, {"status": "unknown", "reason": "video_not_returned"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
