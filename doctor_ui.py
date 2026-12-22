"""doctor_ui.py — واجهة اللوحة لأداة doctor.py (فحص + إصلاح آمن)."""
import os
import sys
import json
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
ALLOWED = {"chmod_scripts", "start_crond", "cron_names", "restore_truncated"}


def _run(args, timeout):
    try:
        r = subprocess.run([sys.executable, os.path.join(BASE, "doctor.py")] + args,
                           cwd=BASE, capture_output=True, text=True, timeout=timeout)
        out = r.stdout.strip()
        if not out:
            return {"error": (r.stderr or "no output")[-200:]}
        return json.loads(out.splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except Exception as e:  # noqa
        return {"error": repr(e)[:200]}


def handle(h, method):
    p = h.path.split("?")[0]
    q = h.path.partition("?")[2]
    if p == "/api/doctor" and method == "GET":
        args = ["--json"]
        if "deep=1" in q:
            args.append("--deep")
        if "tests=1" in q:
            args.append("--tests")
        return h.send_json(_run(args, 300))
    if p == "/api/doctor/fix" and method == "POST":
        d = h.read_body() or {}
        ids = [i for i in (d.get("ids") or []) if i in ALLOWED]
        if not ids:
            return h.send_json({"error": "no valid ids"}, 400)
        return h.send_json(_run(["--json", "--fix", "--only", ",".join(ids)], 300))
    return h.send_json({"error": "unknown"}, 404)
