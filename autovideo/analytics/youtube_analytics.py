"""Source B: YouTube Analytics API v2, and source C (impressions/CTR).

B uses ``reports`` with ``dimensions=video`` and needs the
``yt-analytics.readonly`` scope.  C is not available from
``reports.query`` at all: impressions and CTR come from the Reporting API
reach report (CSV) or manual entry.  Until one of those is wired, C is
reported ``not_configured`` with null values -- CTR is never invented and
never zero-filled.
"""
import json
import os

from .models import (InputError, api_error_from, chunks, response_json,
                     response_status, safe_float, safe_int, urllib_http)

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
METRICS = ("views", "estimatedMinutesWatched", "averageViewDuration",
           "averageViewPercentage", "subscribersGained")
_BATCH_SIZE = 50

_FIELD_MAP = {
    "views": ("views", safe_int),
    "estimatedMinutesWatched": ("estimated_minutes_watched", safe_float),
    "averageViewDuration": ("average_view_duration_seconds", safe_float),
    "averageViewPercentage": ("average_view_percentage", safe_float),
    "subscribersGained": ("subscribers_gained", safe_int),
}

EMPTY_WATCH = {
    "views": None,
    "estimated_minutes_watched": None,
    "average_view_duration_seconds": None,
    "average_view_percentage": None,
    "subscribers_gained": None,
}

EMPTY_REACH = {"impressions": None, "impressions_ctr": None, "source": None}


def fetch_watch(video_ids, start_date, end_date, headers, http=None):
    """Fetch watch metrics for the window; returns ``(found, warnings)``.

    ``found`` maps id -> watch dict.  Videos with no row in the window are
    simply absent from ``found`` (the caller leaves their fields null and
    marks the source partial); they are not zero-filled.
    """
    http = http or urllib_http
    found = {}
    for batch in chunks(video_ids, _BATCH_SIZE):
        response = http(
            "GET", REPORTS_URL, headers=headers,
            params={
                "ids": "channel==MINE",
                "startDate": start_date,
                "endDate": end_date,
                "metrics": ",".join(METRICS),
                "dimensions": "video",
                "filters": "video==" + ",".join(batch),
                "maxResults": 200,
            },
            timeout=30,
        )
        if response_status(response) != 200:
            raise api_error_from(response, "YouTube Analytics API reports")
        body = response_json(response) or {}
        columns = [col.get("name") for col in body.get("columnHeaders") or []
                   if isinstance(col, dict)]
        for row in body.get("rows") or []:
            record = dict(zip(columns, row))
            video_id = record.get("video")
            if not video_id:
                continue
            watch = dict(EMPTY_WATCH)
            for metric, (field_name, convert) in _FIELD_MAP.items():
                if metric in record:
                    watch[field_name] = convert(record.get(metric))
            found[video_id] = watch
    warnings = []
    absent = [v for v in video_ids if v not in found]
    if absent:
        warnings.append(
            "%d video(s) have no Analytics row in the window; watch "
            "metrics left null" % len(absent))
    return found, warnings


def load_manual_reach(path):
    """Load optional manual impressions/CTR from ``analytics_reach.json``.

    Expected shape: ``{"<video_id>": {"impressions": 1234, "ctr": 4.5}}``
    (``impressions_ctr`` is accepted instead of ``ctr``; CTR is a percent).
    Returns ``(reach_by_id, warnings)`` or ``(None, [])`` when the file does
    not exist.  A corrupt file is an InputError, not a silent skip.
    """
    if not os.path.exists(path):
        return None, []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise InputError(
            "manual reach file is unreadable/corrupt: %s" % type(exc).__name__)
    if not isinstance(data, dict):
        raise InputError("manual reach file must be a JSON object by video id")
    reach = {}
    warnings = []
    for video_id, row in data.items():
        if not isinstance(row, dict):
            warnings.append("manual reach row for %s ignored: not an object"
                            % video_id)
            continue
        impressions = safe_int(row.get("impressions"))
        ctr = safe_float(row.get("impressions_ctr", row.get("ctr")))
        if impressions is None and ctr is None:
            warnings.append(
                "manual reach row for %s has neither impressions nor CTR; "
                "ignored" % video_id)
            continue
        reach[str(video_id)] = {
            "impressions": impressions,
            "impressions_ctr": ctr,
            "source": "manual",
        }
    return reach, warnings

