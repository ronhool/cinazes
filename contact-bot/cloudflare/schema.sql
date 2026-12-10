CREATE TABLE IF NOT EXISTS routes (message INTEGER PRIMARY KEY, chat INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS topics (chat INTEGER PRIMARY KEY, topic TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS processed (id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS conversations (chat INTEGER PRIMARY KEY, phase TEXT DEFAULT 'draft', topic TEXT DEFAULT 'Сообщение', header INTEGER);
CREATE TABLE IF NOT EXISTS drafts (chat INTEGER, message INTEGER, copied INTEGER, PRIMARY KEY(chat, message));
CREATE TABLE IF NOT EXISTS message_limits (chat INTEGER, minute INTEGER, count INTEGER NOT NULL, PRIMARY KEY(chat, minute));
CREATE INDEX IF NOT EXISTS message_limits_minute ON message_limits(minute);

CREATE TABLE IF NOT EXISTS draft_expiry (
  chat INTEGER NOT NULL,
  message INTEGER NOT NULL,
  expires INTEGER NOT NULL DEFAULT (unixepoch() + 604800),
  PRIMARY KEY(chat, message),
  FOREIGN KEY(chat, message) REFERENCES drafts(chat, message) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS route_expiry (
  message INTEGER PRIMARY KEY,
  expires INTEGER NOT NULL DEFAULT (unixepoch() + 7776000),
  FOREIGN KEY(message) REFERENCES routes(message) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS draft_expiry_due ON draft_expiry(expires);
CREATE INDEX IF NOT EXISTS route_expiry_due ON route_expiry(expires);

CREATE TRIGGER IF NOT EXISTS track_draft_expiry AFTER INSERT ON drafts
BEGIN
  INSERT INTO draft_expiry(chat, message) VALUES (NEW.chat, NEW.message)
  ON CONFLICT(chat, message) DO NOTHING;
END;
CREATE TRIGGER IF NOT EXISTS track_route_expiry AFTER INSERT ON routes
BEGIN
  INSERT INTO route_expiry(message) VALUES (NEW.message)
  ON CONFLICT(message) DO UPDATE SET expires = excluded.expires;
END;

-- Existing records receive a full retention period from the migration date.
INSERT OR IGNORE INTO draft_expiry(chat, message) SELECT chat, message FROM drafts;
INSERT OR IGNORE INTO route_expiry(message) SELECT message FROM routes;
