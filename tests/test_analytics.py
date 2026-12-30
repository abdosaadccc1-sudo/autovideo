"""Tests for autovideo.analytics.  No network: HTTP is injected."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone

from autovideo.analytics import cli, ranking, report, store
from autovideo.analytics.auth import TokenProvider
from autovideo.analytics.history_index import index_history, load_history
from autovideo.analytics.models import ApiError, AuthError, InputError
from autovideo.analytics.youtube_analytics import fetch_watch
from autovideo.analytics.youtube_data import fetch_videos

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
CFG = {
    "yt_client_id": "cid",
    "yt_client_secret": "csecret",
    "yt_refresh_token": "data-refresh",
}


class FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


def video_item(video_id, views="1000", published="2026-12-20T12:00:00Z",
               privacy="public", title=None):
    statistics = {"likeCount": "10", "commentCount": "2"}
    if views is not None:
        statistics["viewCount"] = views
    return {
        "id": video_id,
        "snippet": {
            "title": title or ("title " + video_id),
            "publishedAt": published,
            "thumbnails": {"high": {"url": "https://img/" + video_id}},
        },
        "statistics": statistics,
        "status": {"privacyStatus": privacy},
        "contentDetails": {"duration": "PT3M30S"},
    }


def analytics_body(rows):
    return {
        "columnHeaders": [
            {"name": name} for name in (
                "video", "views", "estimatedMinutesWatched",
                "averageViewDuration", "averageViewPercentage",
                "subscribersGained")
        ],
        "rows": rows,
    }


class FakeHttp:
    """Routes by URL substring; records every call."""

    def __init__(self, videos=None, watch_rows=None, videos_status=200,
                 watch_status=200, token_status=200):
        self.videos = videos or {}
        self.watch_rows = watch_rows
        self.videos_status = videos_status
        self.watch_status = watch_status
        self.token_status = token_status
        self.calls = []

    def __call__(self, method, url, headers=None, params=None, data=None,
                 timeout=30):
        self.calls.append({"method": method, "url": url, "params": params,
                           "data": data})
        if "oauth2.googleapis.com" in url:
            if self.token_status != 200:
                return FakeResponse(self.token_status,
                                    {"error": "invalid_grant"})
            return FakeResponse(200, {"access_token": "access-123"})
        if "youtube/v3/videos" in url:
            if self.videos_status != 200:
                return FakeResponse(self.videos_status, {"error": {
                    "message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
            ids = (params or {}).get("id", "").split(",")
            items = [self.videos[i] for i in ids if i in self.videos]
            return FakeResponse(200, {"items": items})
        if "youtubeanalytics" in url:
            if self.watch_status != 200:
                reason = ("insufficientPermissions"
                          if self.watch_status == 403 else "badRequest")
                return FakeResponse(self.watch_status, {"error": {
                    "message": "nope", "errors": [{"reason": reason}]}})
            return FakeResponse(200, analytics_body(self.watch_rows or []))
        raise AssertionError("unexpected URL " + url)


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)


class HistoryTests(unittest.TestCase):
    def test_duplicates_and_null_yt(self):
        entries, warnings = index_history([
            {"yt": "a", "title": "first"},
            {"yt": None, "title": "no id"},
            {"yt": "a", "topic": "قصص", "thumb_text": "نص"},
            {"video_id": "b", "title": "second"},
            "not-a-dict",
        ])
        self.assertEqual(list(entries), ["a", "b"])
        self.assertEqual(entries["a"].title, "first")
        self.assertEqual(entries["a"].topic, "قصص")
        self.assertEqual(entries["a"].thumb_text, "نص")
        self.assertTrue(any("duplicate" in w for w in warnings))
        self.assertTrue(any("skipped" in w for w in warnings))

    def test_status_marker_ok_is_not_a_video_id(self):
        entries, warnings = index_history([
            {"yt": "ok", "title": "legacy success marker"},
            {"yt": "abcdefghijk", "title": "real video"},
        ])
        self.assertEqual(list(entries), ["abcdefghijk"])
        self.assertTrue(any("status marker" in w for w in warnings))

    def test_corrupt_history_raises(self):
        with tempfile.TemporaryDirectory() as base:
            path = os.path.join(base, "history.json")
            with open(path, "w") as handle:
                handle.write("{not json")
            with self.assertRaises(InputError):
                load_history(path)
            with self.assertRaises(InputError):
                load_history(os.path.join(base, "missing.json"))


class DataApiTests(unittest.TestCase):
    def test_batches_of_fifty(self):
        ids = ["v%03d" % i for i in range(120)]
        http = FakeHttp(videos={i: video_item(i) for i in ids})
        found, missing, _ = fetch_videos(ids, {}, http=http)
        sizes = [len(c["params"]["id"].split(",")) for c in http.calls]
        self.assertEqual(sizes, [50, 50, 20])
        self.assertEqual(len(found), 120)
        self.assertEqual(missing, [])

    def test_deleted_and_missing_viewcount_stay_null(self):
        http = FakeHttp(videos={
            "alive": video_item("alive", views=None),
        })
        found, missing, warnings = fetch_videos(
            ["alive", "gone"], {}, http=http)
        self.assertEqual(missing, ["gone"])
        self.assertIsNone(found["alive"]["views"])  # never zero
        self.assertEqual(found["alive"]["duration_seconds"], 210)
        self.assertTrue(any("gone" in w for w in warnings))
        self.assertTrue(any("viewCount" in w for w in warnings))

    def test_api_error_is_explicit(self):
        http = FakeHttp(videos_status=403)
        with self.assertRaises(ApiError) as ctx:
            fetch_videos(["a"], {}, http=http)
        self.assertEqual(ctx.exception.status, 403)


class AuthTests(unittest.TestCase):
    def test_analytics_token_not_reused_from_upload_token(self):
        provider = TokenProvider(cfg=CFG, http=FakeHttp())
        with self.assertRaises(AuthError) as ctx:
            provider.access_token("analytics")
        self.assertEqual(ctx.exception.code, "scope_not_configured")
        self.assertIn("yt-analytics.readonly", str(ctx.exception))

    def test_missing_config_names_keys_not_values(self):
        provider = TokenProvider(cfg={}, http=FakeHttp())
        with self.assertRaises(AuthError) as ctx:
            provider.access_token("data")
        self.assertEqual(ctx.exception.code, "missing_config")
        self.assertIn("yt_client_id", str(ctx.exception))

    def test_token_refresh_success_and_failure(self):
        provider = TokenProvider(cfg=CFG, http=FakeHttp())
        self.assertEqual(provider.access_token("data"), "access-123")
        failing = TokenProvider(cfg=CFG, http=FakeHttp(token_status=400))
        with self.assertRaises(AuthError) as ctx:
            failing.access_token("data")
        self.assertEqual(ctx.exception.code, "token_refresh_failed")
        self.assertIn("invalid_grant", str(ctx.exception))
        self.assertNotIn("data-refresh", str(ctx.exception))


class AnalyticsApiTests(unittest.TestCase):
    def test_partial_rows(self):
        http = FakeHttp(watch_rows=[["a", 500, 900.5, 108.0, 51.4, 3]])
        found, warnings = fetch_watch(
            ["a", "b"], "2026-11-27", "2026-12-24", {}, http=http)
        self.assertEqual(found["a"]["views"], 500)
        self.assertEqual(found["a"]["average_view_percentage"], 51.4)
        self.assertNotIn("b", found)
        self.assertTrue(warnings)

    def test_scope_403_and_bad_request_400(self):
        for status in (403, 400):
            http = FakeHttp(watch_status=status)
            with self.assertRaises(ApiError) as ctx:
                fetch_watch(["a"], "2026-11-27", "2026-12-24", {}, http=http)
            self.assertEqual(ctx.exception.status, status)
            self.assertEqual(ctx.exception.scope_missing, status == 403)


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        write_json(os.path.join(self.base, "history.json"), [
            {"yt": "a", "title": "عنوان أ", "topic": "قصص",
             "date": "2026-12-20", "thumb_text": "نص الصورة"},
            # Trimmed repo history: no thumb_text survives.
            {"yt": "b", "title": "عنوان ب", "topic": "قصص",
             "date": "2026-12-20"},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def http_ok(self):
        return FakeHttp(videos={"a": video_item("a"), "b": video_item("b")})

    def test_scope_missing_declared_ctr_null(self):
        snapshot, code = report.collect(
            self.base, now=NOW, http=self.http_ok(), cfg=CFG)
        self.assertEqual(code, 0)
        self.assertEqual(snapshot["sources"]["youtube_data"]["status"], "ok")
        self.assertEqual(
            snapshot["sources"]["youtube_analytics"]["status"],
            "scope_missing")
        self.assertEqual(snapshot["sources"]["reach"]["status"],
                         "not_configured")
        video = snapshot["videos"]["a"]
        self.assertIsNone(video["reach"]["impressions_ctr"])  # not zero
        self.assertIsNone(video["watch"]["average_view_percentage"])
        self.assertEqual(video["thumbnail_identity"], "thumb_text")
        trimmed = snapshot["videos"]["b"]
        self.assertEqual(trimmed["thumbnail_identity"], "url_only")
        self.assertEqual(
            trimmed["data_quality"]["thumbnail_identity_confidence"], "low")

    def test_require_analytics_exit_2(self):
        _, code = report.collect(
            self.base, now=NOW, http=self.http_ok(), cfg=CFG,
            require_analytics=True)
        self.assertEqual(code, 2)

    def test_one_source_fails_other_succeeds(self):
        http = FakeHttp(
            videos_status=500,
            watch_rows=[["a", 500, 900.0, 100.0, 50.0, 1],
                        ["b", 300, 400.0, 90.0, 43.0, 0]])
        snapshot, code = report.collect(
            self.base, now=NOW, http=http, headers_fn=lambda purpose: {})
        self.assertEqual(code, 0)
        self.assertEqual(snapshot["sources"]["youtube_data"]["status"],
                         "error")
        self.assertEqual(snapshot["sources"]["youtube_analytics"]["status"],
                         "ok")
        self.assertIsNone(snapshot["videos"]["a"]["public"]["views"])
        self.assertEqual(
            snapshot["videos"]["a"]["watch"]["average_view_percentage"], 50.0)

    def test_corrupt_date_age_unknown(self):
        write_json(os.path.join(self.base, "history.json"), [
            {"yt": "a", "title": "x", "date": "not-a-date"},
        ])
        http = FakeHttp(videos={"a": video_item("a", published=None)})
        snapshot, _ = report.collect(
            self.base, now=NOW, http=http, headers_fn=lambda purpose: {})
        self.assertIsNone(snapshot["videos"]["a"]["age_hours"])
        self.assertTrue(any("unparseable" in w
                            for w in snapshot["warnings"]))

    def test_manual_reach(self):
        write_json(os.path.join(self.base, "analytics_reach.json"),
                   {"a": {"impressions": 10000, "ctr": 4.5}})
        snapshot, code = report.collect(
            self.base, now=NOW, http=self.http_ok(), cfg=CFG)
        self.assertEqual(code, 0)
        self.assertEqual(snapshot["sources"]["reach"]["status"], "partial")
        self.assertEqual(snapshot["videos"]["a"]["reach"]["impressions_ctr"],
                         4.5)
        self.assertIsNone(snapshot["videos"]["b"]["reach"]["impressions_ctr"])


class RankingTests(unittest.TestCase):
    def video(self, vid, views, age, topic="قصص"):
        return {
            "video_id": vid, "title": vid, "topic": topic,
            "thumb_text": None, "title_variant": None, "thumb_variant": None,
            "age_hours": age,
            "views_per_day": ranking.views_per_day(views, age),
            "watch": {"average_view_percentage": 50.0},
        }

    def test_age_normalised_and_48h_gate(self):
        videos = {
            "old": self.video("old", 10000, 240),    # 1000/day
            "new": self.video("new", 3000, 72),      # 1000/day
            "fresh": self.video("fresh", 9000, 24),  # huge but too young
            "mid": self.video("mid", 600, 72),       # 200/day
        }
        result = ranking.build_rankings(videos)
        top_ids = [v["video_id"] for v in result["top_videos"]]
        self.assertNotIn("fresh", top_ids)
        self.assertEqual(top_ids[-1], "mid")
        group = result["by_topic"]["groups"][0]
        self.assertEqual(group["eligible_count"], 3)
        self.assertEqual(group["median_views_per_day"], 1000.0)
        self.assertEqual(group["verdict"], "ok")

    def test_insufficient_data(self):
        videos = {"a": self.video("a", 100, 96),
                  "b": self.video("b", 100, 96)}
        result = ranking.build_rankings(videos)
        self.assertEqual(result["by_topic"]["verdict"], "insufficient_data")
        self.assertEqual(result["by_topic"]["groups"][0]["verdict"],
                         "insufficient_data")


class StoreTests(unittest.TestCase):
    def test_atomic_write_and_schema(self):
        with tempfile.TemporaryDirectory() as base:
            path = os.path.join(base, "analytics.json")
            store.atomic_write_json(path, {"schema_version": 1, "videos": {}})
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["schema_version"], 1)
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_merge_keeps_last_good_marked_stale(self):
        old = {"videos": {
            "a": {"video_id": "a", "views_per_day": 10.0,
                  "public": {"views": 100}, "watch": {"views": 90},
                  "reach": {"impressions": 500},
                  "data_quality": {"stale": False, "stale_fields": []}},
            "gone": {"video_id": "gone", "public": {"views": 5},
                     "watch": {}, "reach": {}, "data_quality": {}},
        }}
        new = {"videos": {
            "a": {"video_id": "a", "views_per_day": None,
                  "public": {"views": None}, "watch": {"views": None},
                  "reach": {"impressions": None},
                  "data_quality": {"stale": False, "stale_fields": []}},
        }, "warnings": []}
        merged = store.merge_with_previous(new, old)
        self.assertEqual(merged["videos"]["a"]["public"]["views"], 100)
        self.assertTrue(merged["videos"]["a"]["data_quality"]["stale"])
        self.assertIn("public.views",
                      merged["videos"]["a"]["data_quality"]["stale_fields"])
        self.assertIn("gone", merged["videos"])
        self.assertTrue(merged["videos"]["gone"]["data_quality"]["stale"])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        write_json(os.path.join(self.base, "history.json"), [
            {"yt": "a", "title": "عنوان", "topic": "قصص",
             "date": "2026-12-20", "thumb_text": "نص"},
        ])
        self.output = os.path.join(self.base, "analytics.json")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, http, **kwargs):
        lines = []
        code = cli.main([], http=http, now=NOW, base=self.base, cfg=CFG,
                        out=lines.append, **kwargs)
        return code, lines

    def test_end_to_end_success(self):
        http = FakeHttp(videos={"a": video_item("a")})
        code, _ = self.run_cli(http)
        self.assertEqual(code, 0)
        with open(self.output, encoding="utf-8") as handle:
            snapshot = json.load(handle)
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertIn("sources", snapshot)
        self.assertIn("rankings", snapshot)
        self.assertEqual(snapshot["videos"]["a"]["public"]["views"], 1000)

    def test_all_sources_fail_no_previous_status_snapshot_exit_3(self):
        http = FakeHttp(videos_status=500)
        code, _ = self.run_cli(http)
        self.assertEqual(code, 3)
        with open(self.output, encoding="utf-8") as handle:
            snapshot = json.load(handle)
        self.assertEqual(snapshot["sources"]["youtube_data"]["status"],
                         "error")
        self.assertIsNone(snapshot["videos"]["a"]["public"]["views"])

    def test_all_sources_fail_keeps_previous_good(self):
        good = {"schema_version": 1, "videos": {
            "a": {"video_id": "a", "public": {"views": 777},
                  "watch": {}, "reach": {}}}}
        write_json(self.output, good)
        with open(self.output, encoding="utf-8") as handle:
            before = handle.read()
        code, lines = self.run_cli(FakeHttp(videos_status=500))
        self.assertEqual(code, 3)
        with open(self.output, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        self.assertTrue(any("kept" in line for line in lines))

    def test_corrupt_input_exit_4(self):
        with open(os.path.join(self.base, "history.json"), "w") as handle:
            handle.write("{broken")
        code, _ = self.run_cli(FakeHttp())
        self.assertEqual(code, 4)
        self.assertFalse(os.path.exists(self.output))


if __name__ == "__main__":
    unittest.main()

