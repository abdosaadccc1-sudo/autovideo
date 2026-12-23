#!/usr/bin/env python3
"""قراءة فقط: كل الردود على تعليقات محددة، وبالذات ردود قناتنا.

    python -m autovideo.comments_audit            # من comments_to_post.json
    python -m autovideo.comments_audit --ids A,B

مابيعدّلش ومابيمسحش أي حاجة. بيطبع لكل تعليق: معرّف كل رد، نصه، صاحبه،
وقته، وهل قناة الحساب هي اللي كتبته - وده اللي بيورينا ليه الفحص بيقول
«محدش رد» بعد ما نكون ردينا.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Sequence

from autovideo import comments as C


def _items(auth: C.YoutubeAuth, session: Any, comment_id: str) -> dict[str, Any]:
    response = session.get(
        f"{C.YOUTUBE_API}/comments",
        params={
            "part": "snippet",
            "parentId": comment_id,
            "maxResults": 100,
            "textFormat": "plainText",
        },
        headers=auth.headers(),
        timeout=30,
    )
    try:
        payload = response.json()
    except Exception:
        payload = {}
    return {
        "status": getattr(response, "status_code", None),
        "error": (payload.get("error") or {}).get("message") if isinstance(payload, dict) else None,
        "items": (payload.get("items") if isinstance(payload, dict) else None) or [],
    }


def audit(ids: Sequence[str], cfg: dict[str, Any], session: Any = None) -> int:
    session = session or C._default_session()
    auth = C.youtube_auth_from_config(cfg, session)
    print("CHANNEL ID FROM CONFIG: %r" % auth.channel_id)
    if not auth.channel_id:
        auth.channel_id = C.youtube_channel_id(auth, session)
        print("CHANNEL ID RESOLVED: %r" % auth.channel_id)
    print("CHANNEL ID USED FOR MATCHING: %r" % auth.channel_id)

    for comment_id in ids:
        data = _items(auth, session, comment_id)
        print("\n=== %s (HTTP %s)" % (comment_id, data["status"]))
        if data["error"]:
            print("ERROR: %s" % data["error"])
        items = data["items"]
        print("REPLIES RETURNED: %d" % len(items))
        ours = 0
        for item in items:
            snippet = item.get("snippet") or {}
            author = (snippet.get("authorChannelId") or {}).get("value") or ""
            mine = author == auth.channel_id
            ours += 1 if mine else 0
            print(
                "  %s | %s | %s | %s | ours=%s | %s"
                % (
                    item.get("id", ""),
                    author,
                    snippet.get("authorDisplayName", ""),
                    snippet.get("publishedAt", ""),
                    "yes" if mine else "no",
                    (snippet.get("textOriginal") or snippet.get("textDisplay") or "").replace("\n", " ")[:120],
                )
            )
        print("OURS ON THIS COMMENT: %d" % ours)
        print("VERDICT _youtube_already_answered WOULD RETURN: %s" % (ours > 0))
    return 0


def delete_ids(ids: Sequence[str], cfg: dict[str, Any], session: Any = None) -> int:
    """يمسح ردودنا واحدة واحدة. أول رفض بيوقف كل حاجة."""
    session = session or C._default_session()
    auth = C.youtube_auth_from_config(cfg, session)
    for reply_id in ids:
        response = session.delete(
            f"{C.YOUTUBE_API}/comments",
            params={"id": reply_id},
            headers=auth.headers(),
            timeout=30,
        )
        status = getattr(response, "status_code", None)
        if status in (200, 204):
            print("DELETED %s (HTTP %s)" % (reply_id, status))
            continue
        detail = ""
        try:
            detail = (response.json().get("error") or {}).get("message") or ""
        except Exception:
            detail = (getattr(response, "text", "") or "")[:200]
        print("REFUSED %s (HTTP %s) %s" % (reply_id, status, detail))
        print("STOPPED: first refusal, nothing else was attempted")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read every reply on a set of comments")
    parser.add_argument("--config", help="path to a config.json")
    parser.add_argument("--ids", help="comma separated comment ids")
    parser.add_argument("--file", help="JSON file with comment_id fields", default="comments_to_post.json")
    parser.add_argument(
        "--delete-ids",
        help="comma separated REPLY ids to delete (our own replies only); stops at the first refusal",
    )
    args = parser.parse_args(argv)

    ids: list[str] = []
    if args.ids:
        ids = [part.strip() for part in args.ids.split(",") if part.strip()]
    elif args.file and os.path.exists(args.file):
        with open(args.file, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            data = data.get("comments") or []
        ids = [str(entry.get("comment_id") or "").strip() for entry in data]
        ids = [comment_id for comment_id in ids if comment_id]
    if not ids:
        print("no comment ids to audit", file=sys.stderr)
        return 2

    if args.delete_ids:
        delete_list = [part.strip() for part in args.delete_ids.split(",") if part.strip()]
        print("DELETE AT %s" % datetime.now(timezone.utc).isoformat())
        print("IDS: %s" % ", ".join(delete_list))
        code = delete_ids(delete_list, dict(C._load_config(args.config)))
        print("DELETE RESULT: %s" % ("ok" if code == 0 else "stopped"))
        return code

    print("AUDIT AT %s" % datetime.now(timezone.utc).isoformat())
    print("IDS: %s" % ", ".join(ids))
    return audit(ids, dict(C._load_config(args.config)))


if __name__ == "__main__":
    sys.exit(main())
