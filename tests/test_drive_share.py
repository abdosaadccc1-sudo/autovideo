"""Tests for the Drive upload share step: no network, HTTP is injected."""
import json
import os
import tempfile
import unittest

from autovideo.publish import drive

CFG = {
    "yt_client_id": "cid",
    "yt_client_secret": "csecret",
    "drive_refresh_token": "drive-refresh",
    "drive_name": "check.txt",
}


class FakeResponse:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.text = text or json.dumps(self._payload)

    def json(self):
        return self._payload


class FakeHttp:
    """يسجّل النداءات ويرد بالردود المحددة بالترتيب لنفس (method, path)."""

    def __init__(self, permissions_list=None, web_link="https://drive.google.com/x"):
        self.calls = []
        self.permissions_list = permissions_list
        self.web_link = web_link

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs.get("json"), kwargs.get("params")))
        if url == drive.OAUTH_URL:
            return FakeResponse(200, {"access_token": "access"})
        if url == drive.UPLOAD_URL:
            return FakeResponse(200, {"id": "FILE1"})
        if url.endswith("/FILE1/permissions"):
            return FakeResponse(200, {"id": "P1", "role": "reader", "type": "anyone"})
        raise AssertionError("unexpected POST " + url)

    def patch(self, url, **kwargs):
        self.calls.append(("PATCH", url, kwargs.get("json"), kwargs.get("params")))
        return FakeResponse(200, {"id": "FILE1", "webViewLink": self.web_link})

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, None, kwargs.get("params")))
        if url.endswith("/FILE1/permissions"):
            perms = self.permissions_list
            if perms is None:
                perms = [{"id": "P1", "role": "reader", "type": "anyone"}]
            return FakeResponse(200, {"permissions": perms})
        if url.endswith("/FILE1"):
            return FakeResponse(200, {"id": "FILE1", "webViewLink": self.web_link})
        raise AssertionError("unexpected GET " + url)


def _file():
    fd, path = tempfile.mkstemp(suffix=".txt")
    with os.fdopen(fd, "wb") as f:
        f.write(b"autovideo drive check\n")
    return path


class UploadShareTest(unittest.TestCase):
    def test_upload_shares_with_anyone_and_returns_webview_link(self):
        http = FakeHttp()
        path = _file()
        logs = []
        link = drive.upload_final(path, dict(CFG), http=http, log=logs.append)
        os.unlink(path)

        self.assertEqual(link, "https://drive.google.com/x")
        share = [c for c in http.calls
                 if c[0] == "POST" and c[1].endswith("/FILE1/permissions")]
        self.assertEqual(len(share), 1, http.calls)
        self.assertEqual(share[0][2], {"role": "reader", "type": "anyone"})
        self.assertTrue(any("shared with anyone" in line for line in logs), logs)

    def test_share_is_confirmed_from_the_permissions_list(self):
        http = FakeHttp(permissions_list=[{"id": "P2", "role": "owner", "type": "user"}])
        path = _file()
        logs = []
        ok = drive.share_anyone("FILE1", dict(CFG), http=http, log=logs.append)
        os.unlink(path)
        self.assertFalse(ok)
        self.assertTrue(any("not confirmed" in line for line in logs), logs)

    def test_rejected_share_does_not_break_the_upload(self):
        class Rejecting(FakeHttp):
            def post(self, url, **kwargs):
                if url.endswith("/FILE1/permissions"):
                    self.calls.append(("POST", url, kwargs.get("json"), None))
                    return FakeResponse(403, {"error": "insufficientPermissions"})
                return FakeHttp.post(self, url, **kwargs)

        http = Rejecting()
        path = _file()
        logs = []
        link = drive.upload_final(path, dict(CFG), http=http, log=logs.append)
        os.unlink(path)
        self.assertEqual(link, "https://drive.google.com/x")
        self.assertTrue(any("public share rejected" in line for line in logs), logs)

    def test_fallback_view_link_when_webview_link_missing(self):
        http = FakeHttp(web_link="")
        path = _file()
        link = drive.upload_final(path, dict(CFG), http=http, log=lambda *_: None)
        os.unlink(path)
        self.assertEqual(link, drive.VIEW_URL % "FILE1")


if __name__ == "__main__":
    unittest.main()
