# AutoVideo Manager — read-only shadow Worker

This is an isolated GitHub webhook receiver for the Cloudflare Worker named
`autovideo-manager`. It does not call OpenAI, GitHub APIs, or any publishing
platform. It never writes to GitHub. It only stores selected webhook metadata
and delivery IDs in the dedicated D1 database.

## Safety boundaries

- No Cron Trigger is configured. Do not add one: the account-wide quota is
  reserved for `autovideo-scheduler`.
- Do not edit `ops/scheduler/`, `.github/workflows/main.yml`, or
  `.github/workflows/watchdog.yml`.
- Only `issues`, `issue_comment`, `pull_request`, and `workflow_run`
  events are accepted. Other correctly signed events are acknowledged and
  ignored.
- Payload bodies are not stored. Only a SHA-256 hash and bounded metadata are
  persisted.
- HMAC SHA-256 is verified before parsing or storing the event.
- D1's primary key on `github_events.delivery_id` provides idempotency.
- This is not an autonomous AI manager and must not be described as 24/7
  monitored until deployment and the required soak tests are complete.

## Existing D1 schema

The Worker expects the already-created tables:

- `github_events(delivery_id PRIMARY KEY, event_name, action, repository,
  object_number, payload_hash, received_at, processed_at, status)`
- `sync_state(state_key PRIMARY KEY, state_value, updated_at)`
- `audit_log(id, action, target, result, details, created_at)`

The Cloudflare D1 binding must be named `DB`. The Wrangler configuration
points to the existing database `autovideo-manager-db`.

## Local tests

From this directory, run:

```sh
npm test
```

Tests use a local in-memory D1 fake and a test-only secret. They do not connect
to Cloudflare or GitHub.

## Deployment and webhook configuration — owner action required

1. In the `autovideo-manager` Worker, deploy this directory using Wrangler
   after reviewing the files. Do not deploy from the scheduler project.
2. Confirm the D1 binding is exactly `DB` and points to
   `autovideo-manager-db`.
3. Add a Worker secret named `GITHUB_WEBHOOK_SECRET` using Cloudflare's
   secret input. Generate a fresh high-entropy value locally; never commit or
   paste it into chat.
4. In GitHub repository Settings → Webhooks, add
   `https://autovideo-manager.abdosaadccc1.workers.dev/webhooks/github`,
   choose **application/json**, use the same secret, and select only:
   `Issues`, `Issue comments`, `Pull requests`, and `Workflow runs`.
5. Check the Worker endpoint `/health`; then use GitHub's **Redeliver**
   action on a test delivery and verify exactly one row in D1. Redeliver the
   same delivery again and verify it is reported as a duplicate.
6. Restart/redeploy the Worker and verify that existing D1 rows and
   `sync_state` remain. D1 is external durable state; Worker memory is not
   used for persistence.

Do not create a Cloudflare API token or GitHub App as part of this setup unless
the owner separately approves the exact permissions. No deployment token is
needed for the first manual deployment.
