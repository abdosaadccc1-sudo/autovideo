-- Reference schema for a new isolated database only.
-- The existing autovideo-manager-db was created manually by the owner.
-- Do not run this against the production scheduler database.
CREATE TABLE IF NOT EXISTS github_events (
  delivery_id TEXT PRIMARY KEY,
  event_name TEXT NOT NULL,
  action TEXT,
  repository TEXT,
  object_number INTEGER,
  payload_hash TEXT NOT NULL,
  received_at TEXT NOT NULL,
  processed_at TEXT,
  status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (
  state_key TEXT PRIMARY KEY,
  state_value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  action TEXT NOT NULL,
  target TEXT NOT NULL,
  result TEXT NOT NULL,
  details TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_github_events_received_at ON github_events(received_at);
CREATE INDEX IF NOT EXISTS idx_github_events_status ON github_events(status);
