"""Source A: YouTube Data API v3 ``videos.list``.

Follows the pattern of the legacy ``report_views.py`` (ids from history,
batches of 50, explicit failure) and avoids the old ``yt_analytics.py``
failure mode of swallowing errors and turning absence into zero: a deleted
video or a missing ``viewCount`` stays ``None`` and is named in warnings.
"""
from .models import (api_error_from, chunks, parse_datetime, isoformat,
                     parse_duration_seconds, response_json, response_status,
                     safe_int, urllib_http)

VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
BATCH_SIZE = 50
_PARTS = "snippet,statistics,status,contentDetails"


def _parse_item(item):
    snippet = item.get("snippet") or {}
    statistics = item.get("statistics") or {}
    status = item.get("status") or {}
    details = item.get("contentDetails") or {}
    thumbnails = {}
    for size, thumb in (snippet.get("thumbnails") or {}).items():
        if isinstance(thumb, dict) and thumb.get("url"):
            thumbnails[size] = thumb["url"]
    privacy = status.get("privacyStatus") or None
    published = parse_datetime(snippet.get("publishedAt"))
    return {
        "title": snippet.get("title") or None,
        "published_at": isoformat(published),
        "privacy": privacy,
        "is_public": (privacy == "public") if privacy else None,
        "duration_seconds": parse_duration_seconds(details.get("duration")),
        "thumbnail_urls": thumbnails or None,
        # Statistics the API omits (hidden likes, disabled comments, ...)
        # remain None; they are not zero.
        "views": safe_int(statistics.get("viewCount")),
        "likes": safe_int(statistics.get("likeCount")),
        "comments": safe_int(statistics.get("commentCount")),
    }


def fetch_videos(video_ids, headers, http=None):
    """Fetch public statistics for ``video_ids`` in batches of 50.

    Returns ``(found, missing, warnings)``: ``found`` maps id -> public dict,
    ``missing`` lists ids the API did not return (deleted/private/unknown).
    Raises ApiError on a failed batch; partial batch success is not hidden
    because the caller records the source as failed/partial explicitly.
    """
    http = http or urllib_http
    found = {}
    warnings = []
    for batch in chunks(video_ids, BATCH_SIZE):
        response = http(
            "GET", VIDEOS_URL, headers=headers,
            params={"part": _PARTS, "id": ",".join(batch), "maxResults": 50},
            timeout=30,
        )
        if response_status(response) != 200:
            raise api_error_from(response, "YouTube Data API videos.list")
        body = response_json(response) or {}
        for item in body.get("items") or []:
            video_id = item.get("id")
            if video_id:
                found[video_id] = _parse_item(item)
    missing = [video_id for video_id in video_ids if video_id not in found]
    for video_id in missing:
        warnings.append(
            "video %s not returned by Data API (deleted, private or "
            "unknown); metrics left null" % video_id)
    for video_id, public in found.items():
        if public["views"] is None:
            warnings.append(
                "video %s has no viewCount in Data API response; views "
                "left null, not zero" % video_id)
    return found, missing, warnings

