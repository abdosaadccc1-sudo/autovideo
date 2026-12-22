import http.server
import json
import os
import secrets
import subprocess
import time
import urllib.parse

import requests

BASE = os.path.expanduser("~/autovideo")
CONFIG = os.path.join(BASE, "config.json")
PORT = 8080
REDIR = f"http://127.0.0.1:{PORT}"
SCOPE = "https://www.googleapis.com/auth/drive.file"

with open(CONFIG, encoding="utf-8") as f:
    cfg = json.load(f)

for key in ("yt_client_id", "yt_client_secret"):
    if not cfg.get(key):
        raise SystemExit("FAILED: OAuth client configuration missing")

if cfg.get("drive_refresh_token"):
    raise SystemExit("STOP: drive_refresh_token already exists; refusing to overwrite")

state = secrets.token_urlsafe(24)
params = {
    "client_id": cfg["yt_client_id"],
    "redirect_uri": REDIR,
    "response_type": "code",
    "scope": SCOPE,
    "access_type": "offline",
    "prompt": "consent",
    "state": state,
}
url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
got = {}

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        got.update({k: v[0] for k, v in q.items() if v})
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("تم استلام رد Google. ارجع إلى Termux.".encode("utf-8"))

    def log_message(self, *args):
        pass

srv = http.server.HTTPServer(("127.0.0.1", PORT), Handler)
srv.timeout = 5

print("فتح صفحة موافقة Google Drive...")
try:
    subprocess.run(
        ["am", "start", "-a", "android.intent.action.VIEW", "-d", url],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
except OSError:
    print("افتح رابط الموافقة التالي في المتصفح:")
    print(url)

deadline = time.time() + 300
try:
    while not got and time.time() < deadline:
        srv.handle_request()
finally:
    srv.server_close()

if got.get("error"):
    raise SystemExit("FAILED: Google authorization was not granted")
if not got.get("code"):
    raise SystemExit("FAILED: authorization timeout")
if got.get("state") != state:
    raise SystemExit("FAILED: state mismatch")

try:
    response = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cfg["yt_client_id"],
            "client_secret": cfg["yt_client_secret"],
            "code": got["code"],
            "redirect_uri": REDIR,
            "grant_type": "authorization_code",
        },
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
except Exception as e:
    raise SystemExit(f"FAILED: token exchange ({type(e).__name__})")

refresh = data.get("refresh_token")
if not refresh:
    raise SystemExit("FAILED: Google did not return a refresh token; config unchanged")

cfg["drive_refresh_token"] = refresh
tmp = CONFIG + ".drive.tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(cfg, f, ensure_ascii=False, indent=1)
os.chmod(tmp, 0o600)
os.replace(tmp, CONFIG)

print("DRIVE_TOKEN_SAVED")
print("YouTube refresh token was not modified.")
