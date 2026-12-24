"""توكن يوتيوب جديد: فحص نوع العميل، رابط الموافقة، وتبديل الكود بتوكن.

  python -m autovideo.publish.yt_consent --probe     ← نوع العميل وأي redirect مقبول
  python -m autovideo.publish.yt_consent --url       ← رابط الموافقة وبس
  python -m autovideo.publish.yt_consent --code 4/0  ← يبدّل الكود ويطبع التوكن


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
# صلاحية درايف: بس الملفات اللي التطبيق بيعملها، مش كل الدرايف.
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
# صلاحية قراءة تحليلات يوتيوب: نفس الموافقة بتغطي درايف والرفع والتحليلات.
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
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


CANDIDATE_REDIRECTS = ("http://localhost:8080",
                       "http://127.0.0.1:8080",
                       "urn:ietf:wg:oauth:2.0:oob")


def probe(client_id, redirects=CANDIDATE_REDIRECTS, http=None, scopes=SCOPES):
    """[{"redirect", "status", "error"}] لكل redirect مرشّح.

    بيسأل Google من غير أي سرّ: لو العميل من نوع installed، أي منفذ على
    localhost مقبول؛ ولو web application، لازم يكون الـURI مسجّل عنده.
    """
    opener = http or urllib.request.urlopen
    out = []
    for redirect in redirects:
        url = consent_url(client_id, redirect, scopes=scopes)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "autovideo-consent"})
            with opener(req, timeout=30) as r:
                body = r.read().decode("utf-8", "replace")
                status = getattr(r, "status", 200)
        except Exception as e:
            status = getattr(e, "code", 0) or 0
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = str(e)
        low = body.lower()
        error = ""
        for known in ("redirect_uri_mismatch", "invalid_client",
                      "invalid_request", "disallowed_useragent"):
            if known in low:
                error = known
                break
        out.append({"redirect": redirect, "status": status, "error": error,
                    "ok": status == 200 and not error})
    return out


def classify(results):
    """(نوع العميل، redirect مقبول أو "") من نتيجة الفحص."""
    for item in results or []:
        if item.get("ok"):
            return "installed/desktop (loopback accepted)", item["redirect"]
    if any(i.get("error") == "redirect_uri_mismatch" for i in results or []):
        return "web application (registered redirect required)", ""
    return "unknown", ""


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

    try:
        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        print("المنفذ %d مشغول (%s) - جرّب --port 8090 أو استخدم --code" % (port, e),
              flush=True)
        raise SystemExit(2)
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
    if "--probe" in argv:
        results = probe(client_id)
        kind, ok_redirect = classify(results)
        for item in results:
            print("%-32s HTTP %-4s %s" % (item["redirect"], item["status"],
                                          item["error"] or "consent page"), flush=True)
        print("CLIENT TYPE: " + kind, flush=True)
        print("REDIRECT TO USE: " + (ok_redirect or "none accepted - register one in the console"),
              flush=True)
        return 0

    redirect = str(cfg.get("yt_redirect_uri") or "").strip() or "http://localhost:%d" % port

    # --drive بيضيف صلاحية درايف لنفس الموافقة: توكن واحد ليوتيوب ودرايف،
    # وبيتحفظ في DRIVE_REFRESH_TOKEN عشان توكن يوتيوب يفضل زي ما هو.
    # --drive بيجيب معاه صلاحية التحليلات كمان عشان موافقة واحدة تكفي التلاتة.
    scopes = (SCOPES + (DRIVE_SCOPE, ANALYTICS_SCOPE)
              if "--drive" in argv else SCOPES)

    if "--url" in argv:
        print(consent_url(client_id, redirect, port, scopes=scopes), flush=True)
        return 0

    if not code:
        print("افتح الرابط ده من المتصفح ووافق:\n", flush=True)
        print(consent_url(client_id, redirect, port, scopes=scopes), flush=True)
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
    if "--drive" in argv:
        print("\nحط القيمة اللي تحت دي في السرّ DRIVE_REFRESH_TOKEN "
              "وكذلك في السرّ YT_ANALYTICS_REFRESH_TOKEN (نفس التوكن بيخدم الاتنين):\n",
              flush=True)
    else:
        print("\nحط القيمة اللي تحت دي في السرّ YT_REFRESH_TOKEN:\n", flush=True)
    # التوكن بيتطبع عشان يتحط في السرّ، بس لازم يتقنّع في لوج Actions الأول:
    # توكن في لوج = توكن اتسرّب، حتى في ريبو خاص.
    if os.environ.get("GITHUB_ACTIONS"):
        print("::add-mask::%s" % token, flush=True)
    print(token, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
