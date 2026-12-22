import ast
from types import SimpleNamespace

source = open("auto_video_candidate.py", encoding="utf-8").read()
tree = ast.parse(source)
tree.body += ast.parse(__import__("pathlib").Path("av/errors.py").read_text(encoding="utf-8")).body

wanted = {
    "GeminiTransientError", "QuotaStop", "PermanentError",
    "backoff", "is_transient", "_where", "run_with_retry"
}
nodes = [
    n for n in tree.body
    if getattr(n, "name", None) in wanted
]

found = {getattr(n, "name", None) for n in nodes}
if found != wanted:
    raise SystemExit("Missing definitions: " + repr(wanted - found))

env = {
    "CFG": {"max_retries": 3},
    "time": SimpleNamespace(sleep=lambda _: None),
    "notify": lambda *a, **k: None,
    "requests": SimpleNamespace(RequestException=OSError),
    "subprocess": SimpleNamespace(TimeoutExpired=TimeoutError),
    "json": SimpleNamespace(JSONDecodeError=ValueError),
    "os": SimpleNamespace(path=SimpleNamespace(basename=lambda x: x)),
}

exec(compile(ast.Module(body=nodes, type_ignores=[]),
             "retry_test", "exec"), env)

env["backoff"] = lambda *a: 0

# Test 1: temporary failure, then success
calls = []
def fake_main():
    calls.append(1)
    if len(calls) == 1:
        raise env["GeminiTransientError"]("temporary")
    return 0

env["main"] = fake_main
result = env["run_with_retry"]()
assert result == 0 and len(calls) == 2
print("PASS transient retry:", len(calls), "attempts")

# Test 2: permanent failure must not retry
calls.clear()
def permanent_main():
    calls.append(1)
    raise env["PermanentError"]("bad input")

env["main"] = permanent_main
result = env["run_with_retry"]()
assert result == 1 and len(calls) == 1
print("PASS permanent stop:", len(calls), "attempt")

# Test 3: quota stop must not retry
calls.clear()
def quota_main():
    calls.append(1)
    raise env["QuotaStop"]("quota")

env["main"] = quota_main
result = env["run_with_retry"]()
assert result == 2 and len(calls) == 1
print("PASS quota stop:", len(calls), "attempt")

print("ALL RETRY LOOP TESTS PASSED")
