# OpenAI Project Manager — Architecture Proposal

Status: proposal only; not deployed.
Owner: project owner.
Coordinator design: OpenAI-powered manager agent.
Date: 2026-12-28 (Africa/Cairo).

## Objective

Build a persistent cloud agent whose actual reasoning model is selected from OpenAI's API. It should coordinate AutoVideo work, review evidence, assign one owner per task, and maintain the official coordination record in GitHub Issue #4 and `docs/coordination/`.

This is a separate service. It is NOT the current ChatGPT conversation or GPT-6 session, and it must never claim to be continuously running until a deployed runtime, scheduler, credentials, and successful health checks prove that.

## Recommended architecture

- Runtime: a separately deployed cloud service with a scheduler and webhook endpoint. Prefer a small isolated control-plane service rather than changing AutoVideo's publishing workflows.
- Model: OpenAI Responses API, or OpenAI Agents SDK if its orchestration/session features are needed. Model ID must be configurable and validated against the user's API project.
- State: durable database for agent sessions, task ownership, checkpoints, event cursors, approvals, and audit records. GitHub Issue #4 and `docs/coordination/` remain the project-facing source of truth.
- GitHub access: dedicated GitHub App installation with least-privilege permissions. Start read-only; add branch/PR write permissions only after review. Never request Actions secrets read access.
- Inputs: GitHub webhooks (issues, comments, pull requests, workflow runs) plus a scheduled reconciliation poll.
- Outputs: propose tasks, comment in Issue #4, create task branches/PRs only when enabled, and write auditable reports. No publishing actions.
- Multi-agent delegation: the manager may prepare specialist assignments and route them through GitHub issues/PRs. It cannot assume other agents have callable APIs; collaboration is asynchronous through GitHub.

## Non-negotiable safety rules

1. No merge to `main` by the manager or its subagents.
2. No public publishing, social posting, account linking, payment, token rotation, or secret changes.
3. No reading, printing, committing, or copying secrets. Store OpenAI and GitHub credentials only as deployment secrets.
4. Never edit `.github/workflows/main.yml`, `.github/workflows/watchdog.yml`, scheduler files, or publishing paths in the bootstrap phase.
5. Do not modify PRs #16, #29, #30, or #31; do not close Issues #18–#22.
6. Preserve the religious accuracy guard and fail-closed behavior.
7. One owner and one branch per task. Verify CI and inspect artifacts before reporting completion.
8. Treat agent claims as untrusted until verified from GitHub state or run evidence.
9. Ask the project owner before any change involving money, credentials, permissions, publishing, merging, or irreversible actions.
10. The owner is the final authority for merge and public release decisions. Existing docs that delegate merge authority to Instinct must be reconciled by the owner before deployment.

## Phased rollout

### Phase 0 — design and access inventory (this branch)
- Documentation only.
- Confirm available hosting, GitHub App permissions, OpenAI API project, expected spend ceiling, and notification channel.
- No production changes.

### Phase 1 — read-only shadow agent
- Deploy an isolated service with read-only GitHub access.
- Import the current working agreement and coordination files as versioned instructions.
- Observe Issue #4 and workflow runs; produce private/visible recommendations without assigning or editing work.
- Run scheduled health checks and publish a daily status report.
- Add budget caps, rate limits, idempotency, audit logging, and kill switch.

### Phase 2 — task coordination
- Allow comments and task issue creation in #4 only.
- Require owner approval before assigning work to agents or opening PRs.
- Keep all code changes on isolated branches; no merge capability.

### Phase 3 — controlled implementation
- Enable narrowly scoped branch and PR creation.
- Require CI success and independent review.
- Keep merge and publishing permissions unavailable to the agent.

## Acceptance criteria for 24/7 claim

Do not describe the agent as persistent until all are demonstrated:
- deployed service URL and scheduler configuration;
- health checks across at least 24 hours;
- successful webhook delivery and scheduled reconciliation;
- durable state survives restarts;
- duplicate events are idempotent;
- OpenAI usage and spend limits are enforced;
- notifications work;
- kill switch and credential rotation procedure are tested.

## Required owner inputs before deployment

- Confirm a hosting provider/account that can run the isolated service.
- Create an OpenAI API project/key and set a hard monthly budget/usage alert.
- Approve a GitHub App or dedicated token with least-privilege access.
- Choose a notification destination (for example Telegram or email).
- Approve any hosting or API spend.

Never paste API keys, PATs, passwords, or tokens into Issue #4, chat messages, commits, or source files.

## Current verified constraints

- Issue #4 is the official team coordination thread.
- Current working agreement says Instinct merges; a newer owner-directed preference requires the owner to retain final merge authority. This conflict must be reconciled before deployment.
- The repository documents that GitHub Actions scheduled workflows have been unreliable and that the Actions minute quota was exhausted previously. Therefore Actions cron is not the default persistent runtime.
- The current publishing path must remain untouched during this project.
- OpenAI's current platform offers the Responses API and Agents SDK for custom agent runtimes; these are API-based systems, not the current ChatGPT app session.

## Official OpenAI references

- Agents overview: https://developers.openai.com/api/docs/guides/agents
- Agents SDK: https://developers.openai.com/api/docs/guides/agents/sdk
- Responses API migration guide: https://developers.openai.com/api/docs/guides/migrate-to-responses
- Background mode: https://developers.openai.com/api/docs/guides/background
