"""Read ``history.json`` and index it by YouTube video id.

The full history on the owner's machine carries ``thumb_text``; the trimmed
copy committed to the repo (``state_commit.HISTORY_KEEP``) does not.  This
module reads whatever is present and says so: thumbnail identity is derived
later from whether ``thumb_text`` survived, never invented here.
"""
import json
import os

from .models import HistoryEntry, InputError

_ID_KEYS = ("yt", "video_id", "youtube_id")
_TEXT_KEYS = ("title", "topic", "thumb_text", "title_variant", "thumb_variant")
# Legacy history rows may store "ok" as a success marker, not a YouTube ID.
_NON_VIDEO_ID_MARKERS = {"ok"}


def load_history(path):
    """Return the history rows, or raise InputError on unusable input."""
    if not os.path.exists(path):
        raise InputError("history file not found: %s" % os.path.basename(path))
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise InputError("history file is unreadable/corrupt: %s" % type(exc).__name__)
    if isinstance(data, dict):
        # Tolerate a wrapped shape such as {"videos": [...]}.
        for key in ("videos", "history", "items"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise InputError("history file must contain a JSON list of entries")
    return data


def _clean_text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def index_history(rows):
    """Index rows by video id.

    Returns ``(entries, warnings)`` where entries maps video_id to
    HistoryEntry in first-seen order.  Rows without a YouTube id are skipped
    with a warning; duplicates keep the first row and fill only fields the
    first row lacked.
    """
    entries = {}
    warnings = []
    skipped = 0
    for position, row in enumerate(rows):
        if not isinstance(row, dict):
            skipped += 1
            continue
        video_id = None
        for key in _ID_KEYS:
            candidate = _clean_text(row.get(key))
            if candidate:
                if candidate.casefold() in _NON_VIDEO_ID_MARKERS:
                    warnings.append(
                        "history row %d has a status marker (%s), not a "
                        "YouTube video id; skipped" % (position, candidate))
                    video_id = None
                    break
                video_id = candidate
                break
        if not video_id:
            skipped += 1
            continue
        fields = {key: _clean_text(row.get(key)) for key in _TEXT_KEYS}
        entry = HistoryEntry(
            video_id=video_id,
            title=fields["title"],
            topic=fields["topic"],
            date=row.get("date") or row.get("published_at") or row.get("created_at"),
            thumb_text=fields["thumb_text"],
            title_variant=fields["title_variant"],
            thumb_variant=fields["thumb_variant"],
        )
        existing = entries.get(video_id)
        if existing is None:
            entries[video_id] = entry
            continue
        warnings.append(
            "duplicate history entry for video %s at row %d; first kept, "
            "missing fields filled" % (video_id, position))
        for attr in ("title", "topic", "date", "thumb_text",
                     "title_variant", "thumb_variant"):
            if getattr(existing, attr) is None and getattr(entry, attr) is not None:
                setattr(existing, attr, getattr(entry, attr))
    if skipped:
        warnings.append(
            "%d history row(s) skipped: no YouTube video id" % skipped)
    return entries, warnings

