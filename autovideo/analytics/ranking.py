"""Conservative, age-normalised ranking.

Rules that keep small samples from producing confident nonsense:

* a video is only judged after ``MIN_AGE_HOURS`` (48h) of age;
* views are normalised by age (views/day), never compared raw;
* groups are compared by median, not mean;
* a group with fewer than 3 eligible videos gets verdict
  ``insufficient_data``;
* nothing here switches a title or thumbnail automatically -- the output is
  observational evidence for a human/owner decision.
"""
import statistics

from .models import MIN_AGE_HOURS

MIN_GROUP = 3


def age_hours(published, now):
    if published is None or now is None:
        return None
    return (now - published).total_seconds() / 3600.0


def views_per_day(views, age):
    if views is None or age is None or age <= 0:
        return None
    return views / (age / 24.0)


def is_eligible(video):
    age = video.get("age_hours")
    return bool(
        age is not None and age >= MIN_AGE_HOURS
        and video.get("views_per_day") is not None
    )


def _median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def _group_ranking(videos, key_name):
    groups = {}
    excluded = 0
    for video in videos.values():
        key = video.get(key_name)
        if not key:
            excluded += 1
            continue
        groups.setdefault(key, []).append(video)
    rows = []
    eligible_total = 0
    for key, members in groups.items():
        eligible = [m for m in members if is_eligible(m)]
        eligible_total += len(eligible)
        rows.append({
            "key": key,
            "count": len(members),
            "eligible_count": len(eligible),
            "median_views_per_day": _median(
                [m.get("views_per_day") for m in eligible]),
            "median_average_view_percentage": _median(
                [(m.get("watch") or {}).get("average_view_percentage")
                 for m in eligible]),
            "video_ids": [m["video_id"] for m in members],
            "verdict": ("ok" if len(eligible) >= MIN_GROUP
                        else "insufficient_data"),
        })
    rows.sort(key=lambda r: (r["median_views_per_day"] is None,
                             -(r["median_views_per_day"] or 0)))
    return {
        "verdict": ("ok" if eligible_total >= MIN_GROUP
                    else "insufficient_data"),
        "eligible_total": eligible_total,
        "excluded_without_key": excluded,
        "groups": rows,
    }


def build_rankings(videos):
    """Build the rankings block from the snapshot's ``videos`` mapping."""
    eligible = [v for v in videos.values() if is_eligible(v)]
    top = sorted(eligible, key=lambda v: -v["views_per_day"])
    return {
        "minimum_age_hours": MIN_AGE_HOURS,
        "minimum_group_size": MIN_GROUP,
        "note": ("observational only: age-normalised medians; no title or "
                 "thumbnail is switched automatically"),
        "top_videos": [
            {
                "video_id": v["video_id"],
                "title": v.get("title"),
                "views_per_day": v.get("views_per_day"),
                "age_hours": v.get("age_hours"),
            }
            for v in top
        ],
        "by_topic": _group_ranking(videos, "topic"),
        "by_thumbnail_text": _group_ranking(videos, "thumb_text"),
        "by_title_variant": _group_ranking(videos, "title_variant"),
        "by_thumb_variant": _group_ranking(videos, "thumb_variant"),
    }

