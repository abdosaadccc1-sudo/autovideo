"""Read-only YouTube post-upload verification tests."""
import helpers
from autovideo.publish.youtube import verify_youtube_video


def test_verified_video_and_privacy():
    http = helpers.FakeRequests()
    http.get_fn = lambda url, **kw: helpers.FakeResponse(
        200, {"items": [{"status": {
            "uploadStatus": "processed", "privacyStatus": "public"}}]})
    result = verify_youtube_video({"Authorization": "Bearer test"}, "yt-1",
                                  expected_privacy="public", http=http)
    assert result["status"] == "verified"
    assert result["privacy_status"] == "public"
    assert len(http.calls) == 1
    assert http.calls[0][0] == "get"


def test_processing_video_is_pending_not_failed():
    http = helpers.FakeRequests()
    http.get_fn = lambda url, **kw: helpers.FakeResponse(
        200, {"items": [{"status": {
            "uploadStatus": "uploaded", "privacyStatus": "private"}}]})
    result = verify_youtube_video({}, "yt-2", expected_privacy="private", http=http)
    assert result["status"] == "pending"


def test_privacy_mismatch_is_reported_without_mutation():
    http = helpers.FakeRequests()
    http.get_fn = lambda url, **kw: helpers.FakeResponse(
        200, {"items": [{"status": {
            "uploadStatus": "processed", "privacyStatus": "private"}}]})
    result = verify_youtube_video({}, "yt-3", expected_privacy="public", http=http)
    assert result == {
        "status": "mismatch", "reason": "privacy_mismatch",
        "upload_status": "processed", "privacy_status": "private"}
    assert all(method == "get" for method, _ in http.calls)


def test_api_error_becomes_unknown_and_never_raises():
    http = helpers.FakeRequests()
    http.get_fn = lambda url, **kw: helpers.FakeResponse(503, text="offline")
    result = verify_youtube_video({}, "yt-4", http=http)
    assert result == {"status": "unknown", "reason": "HTTPError"}


def test_missing_video_is_unknown():
    http = helpers.FakeRequests()
    http.get_fn = lambda url, **kw: helpers.FakeResponse(200, {"items": []})
    result = verify_youtube_video({}, "yt-5", http=http)
    assert result == {"status": "unknown", "reason": "video_not_returned"}
