#!/usr/bin/env python3
"""Re-authorize YouTube OAuth on Termux and update config.json.

Uses the client already in ~/autovideo/config.json (Desktop app).
Backs up config.json first. Never prints secrets.
"""
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

BASE = os.path.expanduser("~/autovideo")
CFG = os.path.join(BASE, "config.json")
SEC = os.path.join(BASE, "new_secret.json")
PORT = 8080
REDIRECT = f"http://localhost:{PORT}"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

result = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "code" in q or "error" in q:
            result["code"] = q.get("code", [None])[0]
            result["error"] = q.get("error", [None])[0]
            result["state"] = q.get("state", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            "<h2>Done. You can close this tab and go back to Termux.</h2>".encode()
        )

    def log_message(self, *a):
        pass


def main():
    with open(CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    cid = cfg.get("yt_client_id", "")
    csec = cfg.get("yt_client_secret", "")
    if not cid or not csec:
        sys.exit("yt_client_id / yt_client_secret missing in config.json")

    state = secrets.token_urlsafe(16)
    params = {
        "client_id": cid,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)

    srv = HTTPServer(("127.0.0.1", PORT), Handler)
    srv.timeout = 300

    opened = False
    try:
        subprocess.run(["termux-open-url", url], check=True)
        opened = True
    except Exception:
        pass
    if opened:
        print("Browser opened. Approve access, then come back here.")
    else:
        with open(os.path.expanduser("~/auth_url.txt"), "w") as f:
            f.write(url)
        print("Could not open the browser automatically.")
        print("Open the link saved in ~/auth_url.txt manually.")

    print("Waiting for approval (up to 5 minutes)...")
    t0 = time.time()
    while "code" not in result and time.time() - t0 < 300:
        srv.handle_request()
    srv.server_close()

    if result.get("error"):
        sys.exit("Google returned an error: " + str(result["error"]))
    if not result.get("code"):
        sys.exit("No code received (timeout).")
    if result.get("state") != state:
        sys.exit("State mismatch, aborting.")

    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": result["code"],
            "client_id": cid,
            "client_secret": csec,
            "redirect_uri": REDIRECT,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if r.status_code != 200:
        sys.exit(f"Token exchange failed: HTTP {r.status_code} {r.text[:200]}")
    tok = r.json()
    rt = tok.get("refresh_token")
    if not rt:
        sys.exit("No refresh_token in the response. Nothing was changed.")

    backup = CFG + ".bak_" + time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(CFG, backup)
    print("Backup saved:", os.path.basename(backup))

    cfg["yt_client_id"] = cid
    cfg["yt_client_secret"] = csec
    cfg["yt_refresh_token"] = rt
    tmp = CFG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG)
    print("config.json updated (client id, client secret, refresh token).")

    try:
        c = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": "Bearer " + tok["access_token"]},
            timeout=30,
        )
        items = c.json().get("items", [])
        if items:
            print("Connected channel:", items[0]["snippet"]["title"])
        else:
            print("Token works but no channel was returned (HTTP %d)." % c.status_code)
    except Exception as e:
        print("Channel check skipped:", type(e).__name__)


if __name__ == "__main__":
    main()
