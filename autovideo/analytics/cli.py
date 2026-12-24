"""CLI: ``python -m autovideo.analytics``.

Exit codes: 0 success (including declared partial success), 2 analytics
scope missing under ``--require-analytics``, 3 every source failed,
4 corrupt local input.  When every source fails and a previous good
snapshot exists, the old file is left untouched and the exit is non-zero.
"""
import argparse
import json
import os

from . import report as report_mod
from .models import InputError
from .store import (SNAPSHOT_NAME, atomic_write_json, load_snapshot,
                    merge_with_previous, snapshot_has_data)


def _default_base():
    try:
        from autovideo import config
        return config.BASE
    except Exception:
        # Package is <base>/autovideo/analytics; base is two levels up.
        return os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))))


def _load_config(base):
    path = os.path.join(base, "config.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise InputError("config.json is unreadable/corrupt: %s"
                         % type(exc).__name__)
    if not isinstance(data, dict):
        raise InputError("config.json must contain a JSON object")
    return data


def main(argv=None, http=None, headers_fn=None, now=None, base=None,
         cfg=None, out=print):
    parser = argparse.ArgumentParser(
        prog="autovideo.analytics",
        description="Collect YouTube analytics into analytics.json")
    parser.add_argument("--base", default=None,
                        help="project root holding history.json/config.json")
    parser.add_argument("--window-days", type=int, default=28,
                        help="Analytics API window in days (default 28)")
    parser.add_argument("--require-analytics", action="store_true",
                        help="exit 2 if the Analytics API scope is missing")
    parser.add_argument("--output", default=None,
                        help="snapshot path (default <base>/analytics.json)")
    args = parser.parse_args(argv)

    base = base or args.base or _default_base()
    output = args.output or os.path.join(base, SNAPSHOT_NAME)
    try:
        if cfg is None:
            cfg = _load_config(base)
        previous = load_snapshot(output)
        snapshot, code = report_mod.collect(
            base, now=now, http=http, headers_fn=headers_fn, cfg=cfg,
            require_analytics=args.require_analytics,
            window_days=args.window_days)
    except InputError as exc:
        out("ANALYTICS INPUT ERROR: %s" % exc)
        return report_mod.EXIT_INPUT

    if code == report_mod.EXIT_API_FAILURE and snapshot_has_data(previous):
        out("ANALYTICS: every source failed; previous good snapshot kept "
            "unchanged at %s" % output)
        for name, source in snapshot["sources"].items():
            out("  %s: %s%s" % (name, source["status"],
                                 " - " + source["error"]
                                 if source.get("error") else ""))
        return code

    merge_with_previous(snapshot, previous)
    # Rankings must reflect any carried-over (stale) values.
    from .ranking import build_rankings
    snapshot["rankings"] = build_rankings(snapshot["videos"])
    atomic_write_json(output, snapshot)

    out("ANALYTICS: wrote %s (%d videos)" % (output, len(snapshot["videos"])))
    for name, source in snapshot["sources"].items():
        line = "  %s: %s" % (name, source["status"])
        if source.get("detail"):
            line += " (%s)" % source["detail"]
        if source.get("error"):
            line += " - " + source["error"]
        out(line)
    if code == report_mod.EXIT_SCOPE:
        out("ANALYTICS: Analytics API scope missing and "
            "--require-analytics was given")
    elif code == report_mod.EXIT_API_FAILURE:
        out("ANALYTICS: every source failed; status-only snapshot written")
    return code

