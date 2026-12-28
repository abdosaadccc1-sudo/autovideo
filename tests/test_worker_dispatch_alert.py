#!/usr/bin/env python3
"""فشل الـdispatch لازم يبان: أي 4xx/5xx يفتح issue، والفشل الواحد مايتكررش.

قبل كده الفشل كان بيتسجل في لوج Cloudflare بس، يعني موعد مش هينشر ومحدش يعرف.
الاختبارات دي بتشغّل ops/scheduler/worker.js نفسه على node بـfetch مزيّف.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "ops" / "scheduler" / "worker.js"

DRIVER = r'''
const { pathToFileURL } = await import("node:url");
const [workerPath, statusArg, existingArg] = process.argv.slice(2);
const status = Number(statusArg);
const existing = JSON.parse(existingArg);
const calls = [];
globalThis.fetch = async (url, init = {}) => {
  const method = init.method || "GET";
  const u = String(url);
  calls.push({ url: u, method, body: init.body || null });
  if (u.includes("/dispatches")) return new Response("boom", { status });
  if (u.includes("/issues?state=open")) {
    return new Response(JSON.stringify(existing),
      { status: 200, headers: { "content-type": "application/json" } });
  }
  if (/\/issues$/.test(u) && method === "POST") {
    return new Response(JSON.stringify({ number: 7 }),
      { status: 201, headers: { "content-type": "application/json" } });
  }
  return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
};
const mod = await import(pathToFileURL(workerPath).href);
const pending = [];
await mod.default.scheduled(
  { cron: "0,30 * * * *", scheduledTime: "2026-12-28T13:00:00Z" },
  { GITHUB_TOKEN: "t" },
  { waitUntil: (p) => pending.push(p) });
await Promise.all(pending);
console.log(JSON.stringify(calls));
'''


def _run(status, existing=None):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node مش متاح على الجهاز ده")
    tmp = tempfile.mkdtemp()
    try:
        mod = os.path.join(tmp, "worker.mjs")
        shutil.copyfile(str(WORKER), mod)
        drv = os.path.join(tmp, "driver.mjs")
        with open(drv, "w", encoding="utf-8") as f:
            f.write(DRIVER)
        out = subprocess.run([node, drv, mod, str(status), json.dumps(existing or [])],
                             capture_output=True, text=True, timeout=180, cwd=tmp)
        if out.returncode:
            raise AssertionError((out.stderr or out.stdout)[-800:])
        line = [x for x in out.stdout.splitlines() if x.startswith("[")][-1]
        return json.loads(line)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _issue_posts(calls):
    return [c for c in calls if c["method"] == "POST" and c["url"].endswith("/issues")]


class DispatchAlertTests(unittest.TestCase):
    def test_a_failed_dispatch_opens_an_issue(self):
        calls = _run(500)
        posts = _issue_posts(calls)
        self.assertEqual(len(posts), 1, "الفشل لازم يفتح issue واحدة")
        body = json.loads(posts[0]["body"])
        self.assertIn("فشل dispatch", body["title"])
        self.assertIn("500", body["title"])
        self.assertIn("pipelines.yml", body["body"])

    def test_a_successful_dispatch_opens_nothing(self):
        self.assertEqual(_issue_posts(_run(202)), [])

    def test_the_same_failure_is_not_reported_twice(self):
        existing = [{"number": 3, "title": "فشل dispatch: 15:00 pipelines.yml (422)"}]
        calls = _run(422, existing)
        self.assertTrue(any("state=open" in c["url"] for c in calls),
                        "لازم يشوف الـissues المفتوحة قبل ما يفتح واحدة")
        self.assertEqual(_issue_posts(calls), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
