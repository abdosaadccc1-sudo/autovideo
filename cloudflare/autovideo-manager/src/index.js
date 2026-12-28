const encoder = new TextEncoder();
const MAX_BODY_BYTES = 1024 * 1024;
const SUPPORTED_EVENTS = new Set(["issues", "issue_comment", "pull_request", "workflow_run"]);

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function hex(bytes) {
  return [...new Uint8Array(bytes)].map((v) => v.toString(16).padStart(2, "0")).join("");
}

function fromHex(value) {
  if (!/^[0-9a-f]{64}$/i.test(value)) return null;
  return new Uint8Array(value.match(/../g).map((v) => Number.parseInt(v, 16)));
}

function constantTimeEqual(a, b) {
  if (a.length !== b.length) return false;
  let mismatch = 0;
  for (let i = 0; i < a.length; i += 1) mismatch |= a[i] ^ b[i];
  return mismatch === 0;
}

export async function verifyGitHubSignature(rawBody, signatureHeader, secret) {
  if (typeof secret !== "string" || secret.length === 0) return false;
  if (typeof signatureHeader !== "string" || !signatureHeader.startsWith("sha256=")) return false;
  const supplied = fromHex(signatureHeader.slice(7));
  if (!supplied) return false;
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const expected = new Uint8Array(await crypto.subtle.sign("HMAC", key, encoder.encode(rawBody)));
  return constantTimeEqual(expected, supplied);
}

export async function sha256Hex(value) {
  return hex(await crypto.subtle.digest("SHA-256", encoder.encode(value)));
}

export function eventMetadata(eventName, payload) {
  const repository = payload?.repository?.full_name ?? null;
  let objectNumber = null;
  if (eventName === "workflow_run") objectNumber = payload?.workflow_run?.id ?? null;
  else if (eventName === "issue_comment") objectNumber = payload?.issue?.number ?? null;
  else if (eventName === "issues") objectNumber = payload?.issue?.number ?? null;
  else if (eventName === "pull_request") objectNumber = payload?.pull_request?.number ?? null;
  return {
    repository: typeof repository === "string" ? repository.slice(0, 255) : null,
    objectNumber: Number.isSafeInteger(objectNumber) ? objectNumber : null,
    action: typeof payload?.action === "string" ? payload.action.slice(0, 80) : null,
  };
}

async function handleWebhook(request, env) {
  if (!env.DB) return json({ error: "database_binding_missing" }, 503);
  if (!env.GITHUB_WEBHOOK_SECRET) return json({ error: "webhook_secret_not_configured" }, 503);

  const deliveryId = request.headers.get("x-github-delivery") || "";
  const eventName = request.headers.get("x-github-event") || "";
  const signature = request.headers.get("x-hub-signature-256");
  if (!/^[0-9a-f-]{20,128}$/i.test(deliveryId) || !eventName) {
    return json({ error: "invalid_webhook_headers" }, 400);
  }

  const rawBody = await request.text();
  if (encoder.encode(rawBody).byteLength > MAX_BODY_BYTES) return json({ error: "payload_too_large" }, 413);
  const valid = await verifyGitHubSignature(rawBody, signature, env.GITHUB_WEBHOOK_SECRET);
  if (!valid) return json({ error: "invalid_signature" }, 401);

  if (!SUPPORTED_EVENTS.has(eventName)) {
    return json({ ok: true, ignored: true, reason: "event_not_in_shadow_allowlist" }, 202);
  }

  let payload;
  try {
    payload = JSON.parse(rawBody);
  } catch {
    return json({ error: "invalid_json" }, 400);
  }

  const meta = eventMetadata(eventName, payload);
  const payloadHash = await sha256Hex(rawBody);
  const now = new Date().toISOString();
  const insert = await env.DB.prepare(
    "INSERT OR IGNORE INTO github_events " +
    "(delivery_id, event_name, action, repository, object_number, payload_hash, received_at, processed_at, status) " +
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'processed')",
  ).bind(deliveryId, eventName, meta.action, meta.repository, meta.objectNumber, payloadHash, now, now).run();

  const inserted = Number(insert?.meta?.changes ?? 0) > 0;
  await env.DB.prepare(
    "INSERT INTO audit_log (action, target, result, details, created_at) VALUES (?, ?, ?, ?, ?)",
  ).bind(
    "github_webhook_received",
    deliveryId,
    inserted ? "accepted" : "duplicate",
    JSON.stringify({ event: eventName, repository: meta.repository, object_number: meta.objectNumber }),
    now,
  ).run();

  if (inserted) {
    await env.DB.prepare(
      "INSERT INTO sync_state (state_key, state_value, updated_at) VALUES (?, ?, ?) " +
      "ON CONFLICT(state_key) DO UPDATE SET state_value = excluded.state_value, updated_at = excluded.updated_at",
    ).bind("last_delivery_id", deliveryId, now).run();
  }

  return json({ ok: true, duplicate: !inserted, delivery_id: deliveryId }, 200);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      try {
        await env.DB.prepare("SELECT 1 AS ok").first();
        return json({ ok: true, service: "autovideo-manager", mode: "read-only-shadow" });
      } catch {
        return json({ ok: false, error: "database_unavailable" }, 503);
      }
    }
    if (request.method === "POST" && url.pathname === "/webhooks/github") {
      try {
        return await handleWebhook(request, env);
      } catch {
        return json({ error: "webhook_processing_failed" }, 500);
      }
    }
    return json({ error: "not_found" }, 404);
  },
};
