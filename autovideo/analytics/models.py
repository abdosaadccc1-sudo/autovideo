"""Shared value objects, parsing helpers, errors and the default HTTP client.

The HTTP interface used across the package is a plain callable::

    http(method, url, headers=None, params=None, data=None, timeout=30)
        -> response with ``status_code`` (or ``status``), ``json()`` and ``text``

Tests inject a fake callable, so nothing here needs the network to be tested.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

SCHEMA_VERSION = 1
MIN_AGE_HOURS = 48.0


class InputError(Exception):
    """Local input (history/config/previous snapshot) is unusable."""


class AuthError(Exception):
    """OAuth material is missing or a token refresh failed.

    Messages name config *keys* only; values are never included.
    """

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class ApiError(Exception):
    """A Google API call failed; carries a sanitised status/reason only."""

    def __init__(self, status, reason, message):
        super().__init__(message)
        self.status = status
        self.reason = reason or ""

    @property
    def scope_missing(self):
        text = (self.reason + " " + str(self)).lower()
        return self.status == 403 and any(
            marker in text
            for marker in ("insufficient", "scope", "permission", "forbidden")
        )


@dataclass
class SourceResult:
    """Outcome of one data source, exactly as reported in the snapshot."""

    status: str  # ok | partial | not_configured | scope_missing | error
    error: object = None
    detail: object = None

    def as_dict(self):
        out = {"status": self.status}
        if self.error:
            out["error"] = self.error
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass
class HistoryEntry:
    video_id: str
    title: object = None
    topic: object = None
    date: object = None  # raw history date value, unparsed
    thumb_text: object = None
    title_variant: object = None
    thumb_variant: object = None
    extra: dict = field(default_factory=dict)


def parse_datetime(value):
    """Parse an ISO/RFC3339/date value to an aware UTC datetime, or None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def isoformat(value):
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_int(value):
    """int(value) or None.  Absence stays absence; it never becomes zero."""
    if value is None or value == "":
        return None
    try:
        return int(float(value)) if isinstance(value, str) and "." in value else int(value)
    except (TypeError, ValueError):
        return None


def safe_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


_DURATION_RX = re.compile(
    r"^P(?:(?P<days>\d+)D)?T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
    r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?$"
)


def parse_duration_seconds(value):
    """ISO-8601 duration (YouTube ``contentDetails.duration``) to seconds."""
    if not value:
        return None
    match = _DURATION_RX.match(str(value).strip())
    if not match:
        return None
    parts = match.groupdict()
    if all(v is None for v in parts.values()):
        return None
    total = (
        int(parts["days"] or 0) * 86400
        + int(parts["hours"] or 0) * 3600
        + int(parts["minutes"] or 0) * 60
        + float(parts["seconds"] or 0)
    )
    return int(total) if float(total).is_integer() else total


def chunks(items, size):
    items = list(items)
    for start in range(0, len(items), size):
        yield items[start:start + size]


def response_status(response):
    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(response, "status", None)
    return int(status) if status is not None else 0


def response_json(response):
    try:
        data = response.json()
    except Exception:
        text = getattr(response, "text", "") or ""
        try:
            data = json.loads(text)
        except Exception:
            return None
    return data if isinstance(data, dict) else None


def api_error_from(response, label):
    """Build an ApiError from a Google error body without echoing secrets."""
    status = response_status(response)
    body = response_json(response) or {}
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    reason = ""
    errors = error.get("errors") if isinstance(error.get("errors"), list) else []
    if errors and isinstance(errors[0], dict):
        reason = str(errors[0].get("reason") or "")
    if not reason:
        reason = str(error.get("status") or "")
    message = str(error.get("message") or "").strip()
    # Keep the message short and strip anything token-shaped.
    message = re.sub(r"[A-Za-z0-9_\-]{32,}", "<redacted>", message)[:300]
    text = "%s failed: HTTP %s" % (label, status)
    if reason:
        text += " (%s)" % reason
    if message:
        text += ": " + message
    return ApiError(status, reason, text)


class _UrllibResponse:
    def __init__(self, status, body):
        self.status_code = status
        self.text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)

    def json(self):
        return json.loads(self.text)


def urllib_http(method, url, headers=None, params=None, data=None, timeout=30):
    """Default HTTP callable based on urllib; no extra dependency."""
    if params:
        url = url + "?" + urllib.parse.urlencode(params, doseq=True)
    body = None
    final_headers = dict(headers or {})
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        final_headers.setdefault(
            "Content-Type", "application/x-www-form-urlencoded")
    request = urllib.request.Request(
        url, data=body, headers=final_headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _UrllibResponse(response.status, response.read())
    except urllib.error.HTTPError as exc:
        return _UrllibResponse(exc.code, exc.read())

