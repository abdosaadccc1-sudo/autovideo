#!/usr/bin/env python3
"""Tests for posting replies from a file (comments-post.yml).

Everything runs against a fake session: no network, no credentials, no posts.
"""

import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo import comments as C

from test_comments import FakeResponse, FakeSession, cfg


def session_for(answered=False, status=200):
    session = FakeSession()
    items = []
    if answered:
        items = [{"id": "R1", "snippet": {"authorChannelId": {"value": "UC1"}}}]
    session.add("GET", "/comments", FakeResponse(status, {"items": items}))
    session.add("POST", "/comments", FakeResponse(200, {"id": "REPLY1"}))
    return session


def write_file(directory, entries, name="comments_to_post.json"):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False)
    return path


class PostFromFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "comments_log.jsonl")
        self.state = os.path.join(self.tmp.name, "comments_state.json")
        self.configuration = cfg(
            comments_dry_run=False,
            comments_log_path=self.log,
            comments_state_path=self.state,
        )
        patcher = mock.patch.object(
            C, "youtube_auth_from_config",
            lambda configuration, session: C.YoutubeAuth(access_token="t", channel_id="UC1"),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher2 = mock.patch.object(C, "facebook_auth_from_config", lambda configuration, session=None: None)
        patcher2.start()
        self.addCleanup(patcher2.stop)

    def records(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def test_it_posts_every_entry_and_logs_it(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك 🤍"},
            {"comment_id": "C2", "platform": "youtube", "text": "ربنا يكرمك"},
        ])
        session = session_for()
        result = C.post_from_file(path, self.configuration, session=session)

        self.assertEqual([d.comment.comment_id for d in result.sent], ["C1", "C2"])
        posts = session.posts()
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0]["kwargs"]["json"]["snippet"]["textOriginal"], "شكرًا لك 🤍")
        self.assertEqual(posts[1]["kwargs"]["json"]["snippet"]["parentId"], "C2")

        records = self.records()
        self.assertEqual([r["status"] for r in records], ["sent", "sent"])
        self.assertEqual(records[0]["comment_id"], "C1")
        self.assertEqual(records[0]["reply"], "شكرًا لك 🤍")

    def test_it_remembers_what_it_posted(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
        ])
        C.post_from_file(path, self.configuration, session=session_for())
        store = C.Store.load(self.state)
        self.assertTrue(store.already_replied("youtube", "C1"))

    def test_it_refuses_a_file_that_names_an_already_answered_comment(self):
        store = C.Store.load(self.state)
        store.mark_replied("youtube", "C1", "2026-12-23T00:00:00+00:00")
        store.save()
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
        ])
        session = session_for()
        with self.assertRaises(C.CommentsError) as caught:
            C.post_from_file(path, self.configuration, session=session)
        self.assertIn("C1", str(caught.exception))
        self.assertEqual(session.posts(), [])

    def test_it_does_not_post_when_the_thread_already_has_our_reply(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
        ])
        session = session_for(answered=True)
        result = C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(result.sent, [])
        self.assertEqual(session.posts(), [])
        self.assertEqual(result.decisions[0].reason, "already_replied")
        self.assertEqual(self.records()[0]["status"], "skipped")

    def test_it_fails_closed_when_the_check_itself_fails(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
        ])
        session = session_for(status=500)
        result = C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(session.posts(), [])
        self.assertEqual(result.decisions[0].reason, "unverified")

    def test_it_refuses_to_post_when_the_channel_cannot_be_resolved(self):
        # من غير channel_id الفحص بيقول «محدش رد» والرد بيطلع مكرر
        with mock.patch.object(
            C, "youtube_auth_from_config",
            lambda configuration, session: C.YoutubeAuth(access_token="t", channel_id=""),
        ), mock.patch.object(C, "youtube_channel_id", lambda auth, session: ""):
            path = write_file(self.tmp.name, [
                {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
            ])
            session = session_for()
            result = C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(session.posts(), [])
        self.assertTrue(any("قناة" in error for error in result.errors))

    def test_it_resolves_the_channel_before_checking(self):
        with mock.patch.object(
            C, "youtube_auth_from_config",
            lambda configuration, session: C.YoutubeAuth(access_token="t", channel_id=""),
        ), mock.patch.object(C, "youtube_channel_id", lambda auth, session: "UC1"):
            path = write_file(self.tmp.name, [
                {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
            ])
            session = session_for(answered=True)
            result = C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(session.posts(), [])
        self.assertEqual(result.decisions[0].reason, "already_replied")

    def test_a_crashed_post_still_blocks_a_second_attempt(self):
        # السجل بيتحفظ قبل النشر، فمحاولة تانية بعد موت مفاجئ مابتكررش الرد
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "شكرًا لك"},
        ])
        with mock.patch.object(C, "send_youtube_reply", side_effect=C.CommentsError("boom")):
            first = C.post_from_file(path, self.configuration, session=session_for())
        self.assertTrue(any("boom" in error for error in first.errors))
        session = session_for()
        with self.assertRaises(C.CommentsError):
            C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(session.posts(), [])

    def test_it_refuses_an_entry_missing_a_field(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube"},
        ])
        with self.assertRaises(C.CommentsError):
            C.post_from_file(path, self.configuration, session=session_for())

    def test_it_refuses_an_unknown_platform(self):
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "tiktok", "text": "x"},
        ])
        with self.assertRaises(C.CommentsError):
            C.post_from_file(path, self.configuration, session=session_for())

    def test_it_refuses_an_empty_file(self):
        path = write_file(self.tmp.name, [])
        with self.assertRaises(C.CommentsError):
            C.post_from_file(path, self.configuration, session=session_for())

    def test_it_stops_at_the_rate_limit(self):
        self.configuration["comments_max_per_run"] = 1
        path = write_file(self.tmp.name, [
            {"comment_id": "C1", "platform": "youtube", "text": "أ"},
            {"comment_id": "C2", "platform": "youtube", "text": "ب"},
        ])
        session = session_for()
        result = C.post_from_file(path, self.configuration, session=session)
        self.assertEqual(len(result.sent), 1)
        self.assertEqual(len(session.posts()), 1)
        self.assertTrue(any("rate limit" in error for error in result.errors))


class WorkflowTests(unittest.TestCase):
    BASE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        ".github", "workflows")

    def doc(self, name):
        import yaml
        with open(os.path.join(self.BASE, name), encoding="utf-8") as handle:
            return yaml.safe_load(handle)

    def text(self, name):
        with open(os.path.join(self.BASE, name), encoding="utf-8") as handle:
            return handle.read()

    def test_comments_post_is_dispatch_only_on_the_shared_queue(self):
        doc = self.doc("comments-post.yml")
        self.assertIn("workflow_dispatch", doc[True])
        self.assertEqual(doc["concurrency"]["group"], "autovideo-state")
        self.assertEqual(doc["permissions"], {"contents": "write"})

    def test_comments_post_posts_through_the_module_and_then_deletes_the_file(self):
        body = self.text("comments-post.yml")
        self.assertIn("python -m autovideo.comments --post-file comments_to_post.json", body)
        self.assertIn("git rm -q comments_to_post.json", body)
        self.assertLess(
            body.index("--post-file comments_to_post.json"),
            body.index("git rm -q comments_to_post.json"),
            "الملف لازم يتمسح بعد النشر بس",
        )

    def test_the_record_is_committed_even_when_the_post_fails(self):
        steps = self.doc("comments-post.yml")["jobs"]["post"]["steps"]
        commit = [s for s in steps if s.get("name") == "Commit what was recorded"][0]
        self.assertEqual(commit.get("if"), "always()")
        body = self.text("comments-post.yml")
        self.assertIn('steps.post.outcome', body)
        # الملف يتمسح بس لما النشر ينجح
        self.assertLess(
            body.index('steps.post.outcome'),
            body.index("git rm -q comments_to_post.json"),
        )

    def test_comments_workflow_prints_and_commits_the_queue(self):
        steps = [s.get("name") for s in self.doc("comments.yml")["jobs"]["comments"]["steps"]]
        self.assertIn("Print the queue", steps)
        self.assertIn("Commit the queue", steps)
        body = self.text("comments.yml")
        self.assertIn("git add -f comments_queue.json", body)
        self.assertIn("reply_count", body)


class CommandLineTests(unittest.TestCase):
    def test_the_post_file_flag_is_wired(self):
        parser_source = C.main.__doc__ or ""
        with mock.patch.object(C, "post_from_file") as posted:
            posted.return_value = C.RunResult(dry_run=False)
            with mock.patch.object(C, "_load_config", lambda path: {}):
                code = C.main(["--post-file", "comments_to_post.json"])
        self.assertEqual(code, 0)
        self.assertTrue(posted.called)

    def test_a_refusal_exits_two(self):
        with mock.patch.object(C, "post_from_file", side_effect=C.CommentsError("لا")):
            with mock.patch.object(C, "_load_config", lambda path: {}):
                code = C.main(["--post-file", "comments_to_post.json"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
