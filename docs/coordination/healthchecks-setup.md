# Healthchecks.io setup and wiring

The optional client is in `autovideo.healthchecks`. It is deliberately not called by production workflows yet.

1. Create a Healthchecks.io check for each workflow you want to monitor and copy its private ping URL.
2. Store the URL in `CONFIG_JSON` as `healthchecks_ping_url`; do not commit it, paste it into an Issue, or print it in logs.
3. The workflow should send `ping("start")` at job start and `ping("success")` only after the actual job completed successfully. On a known failure, send `ping("fail", short_non_sensitive_summary)`.
4. The current protected workflows (`main.yml`, `pipelines.yml`, `stories.yml`, and `watchdog.yml`) were intentionally not edited. Wiring needs an owner-approved workflow change; a heartbeat from an `always()` cleanup step would create false success signals.

The client accepts only HTTPS URLs on `hc-ping.com`, supports start/success/fail, uses an 8-second timeout, and never logs the private URL. Missing configuration is a no-op.