"""Optional Healthchecks.io heartbeat client. Safe no-op until configured."""
import os
import urllib.parse
import urllib.request

from autovideo import config


def ping(status="success", message=None, opener=None, timeout=8):
    """Send one heartbeat. Returns False if unconfigured or delivery fails.

    HEALTHCHECKS_PING_URL is a secret URL. It is never logged or returned.
    """
    base = str(config.get("healthchecks_ping_url") or os.environ.get("HEALTHCHECKS_PING_URL") or "").strip()
    if not base:
        return False
    try:
        parsed = urllib.parse.urlsplit(base)
        if parsed.scheme != "https" or parsed.hostname != "hc-ping.com" or not parsed.path.strip("/"):
            return False
        state = str(status).lower()
        if state not in ("start", "success", "fail"):
            return False
        suffix = {"start": "/start", "fail": "/fail"}.get(state, "")
        url = base.rstrip("/") + suffix
        body = str(message or "").encode("utf-8")[:2000] or None
        method = "POST" if body else "GET"
        request = urllib.request.Request(url, data=body, method=method)
        response = (opener or urllib.request.urlopen)(request, timeout=timeout)
        try:
            return 200 <= int(getattr(response, "status", 200)) < 300
        finally:
            close = getattr(response, "close", None)
            if close:
                close()
    except Exception as exc:
        print("healthchecks ping failed (%s)" % type(exc).__name__)
        return False