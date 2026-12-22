import http.server
import json
import os
import secrets
import subprocess
import time
import urllib.parse

import requests

p = os.path.expanduser('~/autovideo/config.json')
with open(p, encoding='utf-8') as f:
    c = json.load(f)
for k in ("yt_client_id", "yt_client_secret"):
    if not c.get(k) or c[k] == "YOUR_KEY_HERE":
        print("FAILED: config.json missing", k)
        raise SystemExit(1)

PORT = 8080
REDIR = f"http://127.0.0.1:{PORT}"
STATE = secrets.token_urlsafe(16)
url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": c["yt_client_id"], "redirect_uri": REDIR, "response_type": "code",
    "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly",
    "access_type": "offline", "prompt": "consent", "state": STATE})
got = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "code" in q or "error" in q:
            got.update({k: v[0] for k, v in q.items()})
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Done. You can go back to Termux.")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
srv.timeout = 5
print("Opening Chrome for approval...")
print("لو المتصفح ما فتحش، افتح اللينك ده يدوي:\n" + url)
try:
    subprocess.run(["am", "start", "-a", "android.intent.action.VIEW", "-d", url],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except OSError:
    pass
deadline = time.time() + 300
while "code" not in got and "error" not in got and time.time() < deadline:
    srv.handle_request()
if "code" not in got:
    print("FAILED:", got or "timeout (5 minutes)")
    raise SystemExit(1)
if got.get("state") != STATE:
    print("FAILED: state mismatch")
    raise SystemExit(1)

r = requests.post("https://oauth2.googleapis.com/token", data={
    "code": got["code"], "client_id": c["yt_client_id"],
    "client_secret": c["yt_client_secret"], "redirect_uri": REDIR,
    "grant_type": "authorization_code"}, timeout=60)
d = r.json()
if "refresh_token" not in d:
    print("FAILED:", r.status_code, {k: v for k, v in d.items() if k != "access_token"})
    raise SystemExit(1)
c["yt_refresh_token"] = d["refresh_token"]
tmp = p + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(c, f, ensure_ascii=False, indent=1)
os.chmod(tmp, 0o600)
os.replace(tmp, p)
print("TOKEN_SAVED")
print("تنبيه: لو تطبيق OAuth على حالة Testing فالتوكن هينتهي بعد 7 أيام - انشره In production.")
