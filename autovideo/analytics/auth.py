"""OAuth token handling owned by the analytics module.

Config *key names* only are ever reported; values are never printed, logged
or written to the snapshot.

Token policy (deliberately conservative):

* Source A (Data API) uses ``yt_refresh_token`` -- the token the pipeline
  already holds (``youtube.upload`` + ``youtube.force-ssl``).  Whether it is
  accepted is verified by the API call itself, never assumed.  If only the
  analytics token exists, it is used for A as well.
* Source B (Analytics API) needs the ``yt-analytics.readonly`` scope, which
  the current consent does not grant.  It therefore requires a separate
  ``yt_analytics_refresh_token`` obtained from a consent that includes that
  scope.  The upload token is *not* silently reused for B: that would either
  fail confusingly or, worse, look like coverage it does not have.
"""
from .models import AuthError, response_json, response_status, urllib_http

TOKEN_URL = "https://oauth2.googleapis.com/token"
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"

_CLIENT_ID_KEYS = ("yt_client_id", "youtube_client_id", "google_client_id")
_CLIENT_SECRET_KEYS = ("yt_client_secret", "youtube_client_secret",
                       "google_client_secret")
_DATA_TOKEN_KEYS = ("yt_refresh_token", "youtube_refresh_token",
                    "google_refresh_token")
_ANALYTICS_TOKEN_KEYS = ("yt_analytics_refresh_token",)


def _first(cfg, keys):
    for key in keys:
        value = cfg.get(key)
        if value:
            return key, str(value)
    return None, None


class TokenProvider:
    """Refresh-token -> access-token exchange with per-purpose caching."""

    def __init__(self, cfg=None, http=None):
        self.cfg = dict(cfg or {})
        self.http = http or urllib_http
        self._cache = {}

    def refresh_token_key(self, purpose):
        """Name of the config key that would serve ``purpose``, or None."""
        if purpose == "analytics":
            key, _ = _first(self.cfg, _ANALYTICS_TOKEN_KEYS)
            return key
        key, _ = _first(self.cfg, _DATA_TOKEN_KEYS)
        if key:
            return key
        key, _ = _first(self.cfg, _ANALYTICS_TOKEN_KEYS)
        return key

    def access_token(self, purpose):
        """Return an access token for ``data`` or ``analytics``.

        Raises AuthError with code ``missing_config`` (naming the missing
        keys), ``scope_not_configured`` for analytics without its own token,
        or ``token_refresh_failed``.
        """
        if purpose in self._cache:
            return self._cache[purpose]
        if purpose == "analytics":
            token_key, refresh_token = _first(self.cfg, _ANALYTICS_TOKEN_KEYS)
            if not refresh_token:
                raise AuthError(
                    "scope_not_configured",
                    "yt_analytics_refresh_token is not configured; the "
                    "Analytics API needs a consent including %s, which the "
                    "current upload token does not grant" % ANALYTICS_SCOPE)
        else:
            token_key, refresh_token = _first(self.cfg, _DATA_TOKEN_KEYS)
            if not refresh_token:
                token_key, refresh_token = _first(
                    self.cfg, _ANALYTICS_TOKEN_KEYS)
        client_id_key, client_id = _first(self.cfg, _CLIENT_ID_KEYS)
        secret_key, client_secret = _first(self.cfg, _CLIENT_SECRET_KEYS)
        missing = []
        if not client_id:
            missing.append("yt_client_id")
        if not client_secret:
            missing.append("yt_client_secret")
        if not refresh_token:
            missing.append("yt_refresh_token")
        if missing:
            raise AuthError(
                "missing_config",
                "missing config key(s): %s" % ", ".join(missing))
        response = self.http(
            "POST", TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        body = response_json(response) or {}
        token = body.get("access_token")
        if response_status(response) != 200 or not token:
            # Google's error code (e.g. invalid_grant) is safe to report;
            # the response body as a whole is not echoed.
            code = str(body.get("error") or "unknown")
            raise AuthError(
                "token_refresh_failed",
                "token refresh failed for key %s: HTTP %s (%s)"
                % (token_key, response_status(response), code[:80]))
        self._cache[purpose] = str(token)
        return self._cache[purpose]

    def headers(self, purpose):
        return {"Authorization": "Bearer " + self.access_token(purpose)}

