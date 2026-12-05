-- One row per guestbook entry. Only status = 'approved' rows are ever shown publicly.
CREATE TABLE IF NOT EXISTS entries (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  email       TEXT NOT NULL,          -- private: stored for you, never returned by the public API
  website     TEXT,
  message     TEXT NOT NULL,
  image       BLOB,                   -- small resized photo (JPEG/PNG/WebP), optional
  image_type  TEXT,
  status      TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected
  created     INTEGER NOT NULL,       -- unix seconds
  ip_hash     TEXT NOT NULL,          -- salted hash, for rate limiting only
  msg_hash    TEXT NOT NULL           -- to refuse duplicate messages
);
CREATE INDEX IF NOT EXISTS entries_status_created ON entries (status, created DESC);
CREATE INDEX IF NOT EXISTS entries_ip_created ON entries (ip_hash, created);
