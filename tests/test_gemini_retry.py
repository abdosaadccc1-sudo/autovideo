import ast, json, re, time
from types import SimpleNamespace
from pathlib import Path

source = Path("auto_video_candidate.py").read_text(encoding="utf-8")
tree = ast.parse(source)
tree.body += ast.parse(Path("av/errors.py").read_text(encoding="utf-8")).body

wanted = {
    "GeminiTransientError", "QuotaStop", "PermanentError",
    "gemini", "is_transient"
}
nodes = []
for node in tree.body:
    name = getattr(node, "name", None)
    if name in wanted:
        nodes.append(node)

found = {getattr(n, "name", None) for n in nodes}
if found != wanted:
    raise SystemExit(f"Missing definitions: {wanted - found}")

class NetError(Exception):
    pass

class FakeRequests:
    RequestException = NetError
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
    def post(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

class Response:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self.ok = 200 <= status < 300
        self.payload = payload
        self.text = text
    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload

env = {
    "json": json, "re": re, "time": SimpleNamespace(sleep=lambda _: None),
    "CFG": {"gemini_key": "test-key"},
    "GEMINI_MODEL": "test-model",
}
exec(compile(ast.Module(body=nodes, type_ignores=[]),
             "auto_video_test", "exec"), env)

def run_case(name, responses, expected):
    fake = FakeRequests(responses)
    env["requests"] = fake
    try:
        result = env["gemini"]("test prompt")
        actual = type(result).__name__
    except Exception as e:
        actual = type(e).__name__
    ok = actual == expected
    print(("PASS" if ok else "FAIL"), name,
          "=>", actual, "| calls:", fake.calls)
    if not ok:
        raise SystemExit(1)

run_case("valid JSON",
         [Response(200, {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]})],
         "dict")

run_case("network failure",
         [NetError("offline")] * 3,
         "GeminiTransientError")

run_case("HTTP 500",
         [Response(500, text="server error")] * 3,
         "GeminiTransientError")

run_case("quota 429",
         [Response(429, text="RESOURCE_EXHAUSTED quota exceeded")],
         "QuotaStop")

run_case("HTTP 400",
         [Response(400, text="invalid API key")],
         "PermanentError")

run_case("invalid JSON retries three times",
         [Response(200, {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})] * 3,
         "GeminiTransientError")

run_case("invalid JSON then valid JSON",
         [
             Response(200, {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}),
             Response(200, {"candidates": [{"content": {"parts": [{"text": '{"recovered": true}'}]}}]}),
         ],
         "dict")

print("ALL GEMINI TESTS PASSED")
