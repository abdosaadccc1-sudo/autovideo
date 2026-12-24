"""Snapshot persistence: atomic writes and stale-preserving merges.

``analytics.json`` lives in the project root (BASE), independent of
``history.json``.  A refresh that loses a source must not erase the last
good values: they are carried over and marked ``stale`` so a reader can
tell fresh evidence from remembered evidence.
"""
import copy
import json
import os

from .models import InputError

SNAPSHOT_NAME = "analytics.json"


def load_snapshot(path):
    """Return the previous snapshot dict, None if absent.

    A corrupt previous snapshot is an InputError: silently discarding the
    last good data would defeat the stale-preserving merge.
    """
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise InputError(
            "previous analytics snapshot is unreadable/corrupt: %s"
            % type(exc).__name__)
    if not isinstance(data, dict) or not isinstance(data.get("videos"), dict):
        raise InputError("previous analytics snapshot has an unexpected shape")
    return data


def atomic_write_json(path, payload):
    """Write JSON via tmp file + fsync + os.replace (same directory)."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)
    return path


def snapshot_has_data(snapshot):
    """True when a snapshot carries at least one real metric value."""
    if not snapshot:
        return False
    for video in (snapshot.get("videos") or {}).values():
        if not isinstance(video, dict):
            continue
        public = video.get("public") or {}
        watch = video.get("watch") or {}
        reach = video.get("reach") or {}
        if any(v is not None for v in (
                public.get("views"), watch.get("views"),
                watch.get("average_view_percentage"),
                reach.get("impressions"), reach.get("impressions_ctr"))):
            return True
    return False


def _merge_section(new_section, old_section, stale_fields, prefix):
    merged = dict(new_section or {})
    for key, old_value in (old_section or {}).items():
        if merged.get(key) is None and old_value is not None:
            merged[key] = copy.deepcopy(old_value)
            stale_fields.append("%s.%s" % (prefix, key))
    return merged


def merge_with_previous(new_snapshot, old_snapshot):
    """Carry last-good values into ``new_snapshot`` where refresh lost them.

    Mutates and returns ``new_snapshot``.  Carried values are listed in each
    video's ``data_quality.stale_fields`` and ``data_quality.stale`` is set.
    Videos that vanished from history are kept, marked stale, rather than
    silently dropped.
    """
    if not old_snapshot:
        return new_snapshot
    old_videos = old_snapshot.get("videos") or {}
    new_videos = new_snapshot.setdefault("videos", {})
    for video_id, old_video in old_videos.items():
        if not isinstance(old_video, dict):
            continue
        if video_id not in new_videos:
            kept = copy.deepcopy(old_video)
            quality = kept.setdefault("data_quality", {})
            quality["stale"] = True
            quality.setdefault("stale_fields", []).append("entire_video")
            new_videos[video_id] = kept
            new_snapshot.setdefault("warnings", []).append(
                "video %s no longer in history; previous analytics kept "
                "and marked stale" % video_id)
            continue
        video = new_videos[video_id]
        stale_fields = []
        for section in ("public", "watch", "reach"):
            video[section] = _merge_section(
                video.get(section), old_video.get(section),
                stale_fields, section)
        # Derived fields follow the (possibly carried) public views.
        if "public.views" in stale_fields:
            video["views_per_day"] = old_video.get("views_per_day")
            stale_fields.append("views_per_day")
        if stale_fields:
            quality = video.setdefault("data_quality", {})
            quality["stale"] = True
            quality["stale_fields"] = sorted(set(
                list(quality.get("stale_fields") or []) + stale_fields))
    return new_snapshot

