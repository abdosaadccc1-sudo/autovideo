"""Collect the three sources into one snapshot dict.

Exit-code contract (enforced by the CLI, decided here):

* 0 -- success, including declared partial success;
* 2 -- ``--require-analytics`` was given and source B is missing its scope;
* 3 -- every source failed / produced nothing;
* 4 -- local input is corrupt (raised as InputError, handled by the CLI).
"""
import os
from datetime import datetime, timedelta, timezone

from . import ranking
from .auth import TokenProvider
from .history_index import index_history, load_history
from .models import (SCHEMA_VERSION, ApiError, AuthError, SourceResult,
                     isoformat, parse_datetime, urllib_http)
from .youtube_analytics import EMPTY_REACH, EMPTY_WATCH, fetch_watch, load_manual_reach
from .youtube_data import fetch_videos

EXIT_OK = 0
EXIT_SCOPE = 2
EXIT_API_FAILURE = 3
EXIT_INPUT = 4


def _headers_for(purpose, headers_fn, provider):
    """Injected headers win (tests); otherwise mint via the provider."""
    if headers_fn is not None:
        try:
            return headers_fn(purpose)
        except TypeError:
            return headers_fn()
    return provider.headers(purpose)


def _source_failure(exc):
    if isinstance(exc, AuthError):
        if exc.code == "scope_not_configured":
            return SourceResult("scope_missing", error=str(exc))
        return SourceResult("not_configured", error=str(exc))
    if isinstance(exc, ApiError):
        if exc.scope_missing:
            return SourceResult("scope_missing", error=str(exc))
        return SourceResult("error", error=str(exc))
    return SourceResult("error", error="%s: %s" % (type(exc).__name__, exc))


def collect(base, now=None, http=None, headers_fn=None, cfg=None,
            require_analytics=False, window_days=28,
            history_name="history.json", reach_name="analytics_reach.json"):
    """Build a snapshot from ``base``; returns ``(snapshot, exit_code)``.

    ``http`` and ``headers_fn`` are injectable for tests.  ``cfg`` is the
    already-loaded config dict (key names only are ever reported).
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    http = http or urllib_http
    warnings = []

    rows = load_history(os.path.join(base, history_name))
    entries, history_warnings = index_history(rows)
    warnings.extend(history_warnings)
    video_ids = list(entries.keys())

    end_date = now.date()
    start_date = end_date - timedelta(days=max(1, int(window_days)) - 1)
    window = {
        "days": int(window_days),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }

    provider = TokenProvider(cfg=cfg, http=http)
    sources = {}
    public_by_id = {}
    watch_by_id = {}
    reach_by_id = None

    # --- Source A: Data API -------------------------------------------------
    if not video_ids:
        sources["youtube_data"] = SourceResult(
            "not_configured", error="no YouTube video ids in history")
    else:
        try:
            headers = _headers_for("data", headers_fn, provider)
            public_by_id, missing, fetch_warnings = fetch_videos(
                video_ids, headers, http=http)
            warnings.extend(fetch_warnings)
            if missing and public_by_id:
                sources["youtube_data"] = SourceResult(
                    "partial",
                    detail="%d of %d videos returned"
                           % (len(public_by_id), len(video_ids)))
            elif missing:
                sources["youtube_data"] = SourceResult(
                    "partial", detail="no videos returned by Data API")
            else:
                sources["youtube_data"] = SourceResult("ok")
        except Exception as exc:  # declared, never swallowed
            sources["youtube_data"] = _source_failure(exc)

    # --- Source B: Analytics API -------------------------------------------
    if not video_ids:
        sources["youtube_analytics"] = SourceResult(
            "not_configured", error="no YouTube video ids in history")
    else:
        try:
            headers = _headers_for("analytics", headers_fn, provider)
            watch_by_id, fetch_warnings = fetch_watch(
                video_ids, window["start_date"], window["end_date"],
                headers, http=http)
            warnings.extend(fetch_warnings)
            if watch_by_id and len(watch_by_id) < len(video_ids):
                sources["youtube_analytics"] = SourceResult(
                    "partial",
                    detail="%d of %d videos have watch rows in the window"
                           % (len(watch_by_id), len(video_ids)))
            elif watch_by_id:
                sources["youtube_analytics"] = SourceResult("ok")
            else:
                sources["youtube_analytics"] = SourceResult(
                    "partial", detail="no watch rows in the window")
        except Exception as exc:
            sources["youtube_analytics"] = _source_failure(exc)

    # --- Source C: impressions / CTR ---------------------------------------
    reach_by_id, reach_warnings = load_manual_reach(
        os.path.join(base, reach_name))
    warnings.extend(reach_warnings)
    if reach_by_id:
        covered = [v for v in video_ids if v in reach_by_id]
        sources["reach"] = SourceResult(
            "ok" if len(covered) == len(video_ids) else "partial",
            detail="manual entry for %d of %d videos"
                   % (len(covered), len(video_ids)))
    else:
        sources["reach"] = SourceResult(
            "not_configured",
            error=("impressions/CTR are not exposed by Analytics API "
                   "reports.query; supply the Reporting API reach report "
                   "or a manual analytics_reach.json"),
            detail="values left null, never estimated")

    # --- Assemble videos ----------------------------------------------------
    videos = {}
    for video_id, entry in entries.items():
        public = public_by_id.get(video_id) or {
            "title": None, "published_at": None, "privacy": None,
            "is_public": None, "duration_seconds": None,
            "thumbnail_urls": None, "views": None, "likes": None,
            "comments": None,
        }
        watch = dict(EMPTY_WATCH)
        watch.update(watch_by_id.get(video_id) or {})
        reach = dict(EMPTY_REACH)
        if reach_by_id and video_id in reach_by_id:
            reach.update(reach_by_id[video_id])

        published = parse_datetime(public.get("published_at")) \
            or parse_datetime(entry.date)
        if entry.date is not None and parse_datetime(entry.date) is None \
                and not public.get("published_at"):
            warnings.append(
                "video %s has an unparseable history date; age unknown"
                % video_id)
        age = ranking.age_hours(published, now)
        if age is not None and age < 0:
            warnings.append(
                "video %s publish time is in the future; age unknown"
                % video_id)
            age = None

        if entry.thumb_text:
            identity, confidence = "thumb_text", "high"
        elif public.get("thumbnail_urls"):
            identity, confidence = "url_only", "low"
        else:
            identity, confidence = "unknown", "low"

        missing_fields = []
        if public.get("views") is None:
            missing_fields.append("public.views")
        if watch.get("average_view_percentage") is None:
            missing_fields.append("watch.average_view_percentage")
        if reach.get("impressions_ctr") is None:
            missing_fields.append("reach.impressions_ctr")
        if published is None:
            missing_fields.append("published_at")

        videos[video_id] = {
            "video_id": video_id,
            "title": public.get("title") or entry.title,
            "history_title": entry.title,
            "topic": entry.topic,
            "title_variant": entry.title_variant,
            "thumb_variant": entry.thumb_variant,
            "thumb_text": entry.thumb_text,
            "thumbnail_identity": identity,
            "published_at": isoformat(published),
            "privacy": public.get("privacy"),
            "is_public": public.get("is_public"),
            "age_hours": round(age, 3) if age is not None else None,
            "views_per_day": ranking.views_per_day(public.get("views"), age),
            "public": public,
            "watch": watch,
            "reach": reach,
            "data_quality": {
                "stale": False,
                "stale_fields": [],
                "missing_fields": missing_fields,
                "thumbnail_identity_confidence": confidence,
                "eligible_for_ranking": False,  # filled below
            },
        }
    for video in videos.values():
        video["data_quality"]["eligible_for_ranking"] = \
            ranking.is_eligible(video)

    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": isoformat(now),
        "window": window,
        "sources": {name: result.as_dict()
                    for name, result in sources.items()},
        "videos": videos,
        "rankings": ranking.build_rankings(videos),
        "warnings": warnings,
    }

    produced = bool(public_by_id or watch_by_id or reach_by_id)
    if video_ids and not produced:
        return snapshot, EXIT_API_FAILURE
    if require_analytics and \
            sources["youtube_analytics"].status == "scope_missing":
        return snapshot, EXIT_SCOPE
    return snapshot, EXIT_OK

