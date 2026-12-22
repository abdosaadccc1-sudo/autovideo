import http.server, socketserver, urllib.request, urllib.error, os, sys

PANEL = "http://127.0.0.1:%s" % os.environ.get("PANEL_PORT", "8767")
PORT = int(os.environ.get("UI2_PORT", "8768"))
HERE = os.path.dirname(os.path.abspath(__file__))


class H(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _proxy(self):
        n = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(n) if n else None
        req = urllib.request.Request(PANEL + self.path, data=data, method=self.command,
                                     headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                self._send(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            self._send(e.code, e.read(), e.headers.get("Content-Type", "application/json"))
        except Exception as e:
            self._send(502, ('{"error":"panel unreachable: %s"}' % str(e)[:60]).encode(), "application/json")

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self._proxy()
        body = open(os.path.join(HERE, "ui2.html"), "rb").read()
        self._send(200, body, "text/html; charset=utf-8")

    def do_POST(self):
        if self.path.startswith("/api/"):
            return self._proxy()
        self._send(404, b"not found", "text/plain")

    def log_message(self, *a):
        pass


class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    print("ui2 on http://127.0.0.1:%d  ->  panel %s" % (PORT, PANEL))
    S(("127.0.0.1", PORT), H).serve_forever()
