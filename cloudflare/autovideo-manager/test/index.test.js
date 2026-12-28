import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import worker, { verifyGitHubSignature, eventMetadata } from "../src/index.js";

const secret = "local-test-secret-only";

function signature(body) {
  return "sha256=" + createHmac("sha256", secret).update(body).digest("hex");
}

class FakeDB {
  constructor() {
    this.deliveries = new Set();
    this.audit = [];
    this.state = new Map();
  }
  prepare(sql) {
    return {
      first: async () => ({ ok: 1 }),
      bind: (...args) => ({
        run: async () => {
          if (sql.startsWith("INSERT OR IGNORE INTO github_events")) {
            const id = args[0];
            if (this.deliveries.has(id)) return { meta: { changes: 0 } };
            this.deliveries.add(id);
            return { meta: { changes: 1 } };
          }
          if (sql.startsWith("INSERT INTO audit_log")) {
            this.audit.push(args);
            return { meta: { changes: 1 } };
          }
          if (sql.startsWith("INSERT INTO sync_state")) {
            this.state.set(args[0], args[1]);
            return { meta: { changes: 1 } };
          }
          return { meta: { changes: 1 } };
        },
        first: async () => ({ ok: 1 }),
      }),
    };
  }
}

function webhookRequest(body, delivery = "12345678-1234-1234-1234-123456789012", sig = signature(body)) {
  return new Request("https://manager.example/webhooks/github", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-github-delivery": delivery,
      "x-github-event": "issues",
      "x-hub-signature-256": sig,
    },
    body,
  });
}

test("accepts a valid GitHub HMAC SHA-256 signature", async () => {
  const body = '{"action":"opened"}';
  assert.equal(await verifyGitHubSignature(body, signature(body), secret), true);
});

test("rejects an invalid GitHub signature", async () => {
  assert.equal(await verifyGitHubSignature('{"action":"opened"}', "sha256=" + "0".repeat(64), secret), false);
});

test("extracts only bounded event metadata", () => {
  const meta = eventMetadata("issues", {
    action: "opened",
    repository: { full_name: "owner/repo" },
    issue: { number: 42 },
  });
  assert.deepEqual(meta, { repository: "owner/repo", objectNumber: 42, action: "opened" });
});

test("rejects invalid signatures before touching D1", async () => {
  const db = new FakeDB();
  const response = await worker.fetch(webhookRequest('{"action":"opened"}', undefined, "sha256=" + "0".repeat(64)), {
    DB: db,
    GITHUB_WEBHOOK_SECRET: secret,
  });
  assert.equal(response.status, 401);
  assert.equal(db.deliveries.size, 0);
});

test("stores a delivery once and marks replay as duplicate", async () => {
  const db = new FakeDB();
  const body = JSON.stringify({
    action: "opened",
    repository: { full_name: "owner/repo" },
    issue: { number: 4 },
  });
  const env = { DB: db, GITHUB_WEBHOOK_SECRET: secret };
  const first = await worker.fetch(webhookRequest(body), env);
  const second = await worker.fetch(webhookRequest(body), env);
  assert.equal(first.status, 200);
  assert.equal((await first.json()).duplicate, false);
  assert.equal(second.status, 200);
  assert.equal((await second.json()).duplicate, true);
  assert.equal(db.deliveries.size, 1);
  assert.equal(db.audit.length, 2);
  assert.equal(db.state.get("last_delivery_id"), "12345678-1234-1234-1234-123456789012");
});

test("health endpoint checks the D1 binding", async () => {
  const response = await worker.fetch(new Request("https://manager.example/health"), { DB: new FakeDB() });
  assert.equal(response.status, 200);
  assert.equal((await response.json()).service, "autovideo-manager");
});
