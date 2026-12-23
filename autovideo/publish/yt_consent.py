"""توكن يوتيوب الجديد بأمر واحد: بيطبع رابط الموافقة، وبيستقبل الرجوع، وبيطبع التوكن.

  python -m autovideo.publish.yt_consent

بيستخدم yt_client_id و yt_client_secret من config.json. آخر سطر في الخرج هو
الـrefresh token وبس، عشان يتحط في السرّ YT_REFRESH_TOKEN زي ما هو.
لو المتصفح مارجعش على اللوكال هوست، ممكن تلزق الكود:

  python -m autovideo.publish.yt_consent --code 4/0AX...
"""
import http.server
import json
import os
import sys
import threading
import urllib.parse
import urllib.request

from autovideo import config

SCOPES = ("https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/youtube.force-ssl")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_PORT = 8080


def consent_url(client_id, redirect_uri, port=DEFAULT_PORT, scopes=SCOPES):
    """رابط الموافقة اللي يفتحه من الموبايل."""
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
    })


def exchange(client_id, client_secret, code, redirect_uri, http=None):
    """يحوّل الكود لـrefresh token. بيرجع (token, error)."""
    opener = http or urllib.request.urlopen
    body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }).encode()
    try:
        req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        with opener(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        return "", "%s %s" % (repr(e)[:160], detail)
    if data.get("refresh_token"):
        return data["refresh_token"], ""
    return "", str(data.get("error_description") or data.get("error") or "no refresh_token")[:300]


def _wait_for_code(port=DEFAULT_PORT, timeout=600):
    """يستقبل /?code=... على اللوكال هوست ويرجّع الكود."""
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got["code"] = (q.get("code") or [""])[0]
            got["error"] = (q.get("error") or [""])[0]
            msg = ("تم. ارجع للطرفية." if got.get("code")
                   else ("فشل: " + got.get("error", "مفيش كود"))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg)

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 1
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    waited = 0.0
    while not got.get("code") and not got.get("error") and waited < timeout:
        thread.join(1)
        waited += 1
    server.shutdown()
    return got.get("code", ""), got.get("error", "")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    code = ""
    port = DEFAULT_PORT
    if "--code" in argv:
        i = argv.index("--code")
        if i + 1 < len(argv):
            code = argv[i + 1]
    if "--port" in argv:
        i = argv.index("--port")
        if i + 1 < len(argv):
            try:
                port = int(argv[i + 1])
            except ValueError:
                port = DEFAULT_PORT

    cfg = config.CFG
    client_id = str(cfg.get("yt_client_id") or "").strip()
    client_secret = str(cfg.get("yt_client_secret") or "").strip()
    if not client_id or not client_secret:
        print("محتاج yt_client_id وyt_client_secret في config.json الأول", flush=True)
        return 2
    redirect = "http://localhost:%d" % port

    if not code:
        print("افتح الرابط ده من المتصفح ووافق:\n", flush=True)
        print(consent_url(client_id, redirect, port), flush=True)
        print("\nمستني الرجوع على %s ..." % redirect, flush=True)
        code, err = _wait_for_code(port)
        if not code:
            print("مفيش كود (%s). لو الصفحة مارجعتش، الزق الكود بـ--code"
                  % (err or "انتهى الوقت"), flush=True)
            return 1

    token, error = exchange(client_id, client_secret, code, redirect)
    if not token:
        print("فشل تبديل الكود: " + error, flush=True)
        return 1
    print("\nحط القيمة اللي تحت دي في السرّ YT_REFRESH_TOKEN:\n", flush=True)
    print(token, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
