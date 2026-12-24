"""YouTube analytics collection for autovideo.

Three explicitly-labelled sources are supported:

* A: YouTube Data API v3 ``videos.list`` (public statistics).
* B: YouTube Analytics API v2 ``reports`` (watch time and retention).
* C: impressions / CTR, which the Analytics API does not expose through
  ``reports.query``; supplied manually or reported as unavailable.

Missing data is always ``None`` plus a status/warning, never zero.
"""

__all__ = ["__version__"]
__version__ = "1"

