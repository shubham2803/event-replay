"""SQLite schema for event store."""

SCHEMA_SQL = """
-- Commands table stores all executed commands with their environment
CREATE TABLE IF NOT EXISTS commands (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    payload TEXT NOT NULL,
    env TEXT NOT NULL,
    correlation_id TEXT,
    timestamp TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Events table stores all events produced by commands
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    payload TEXT NOT NULL,
    command_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (command_id) REFERENCES commands(id)
);

-- Index for correlation ID lookups
CREATE INDEX IF NOT EXISTS idx_commands_correlation ON commands(correlation_id);

-- Index for command_id lookups on events
CREATE INDEX IF NOT EXISTS idx_events_command ON events(command_id);

-- Index for timestamp ordering
CREATE INDEX IF NOT EXISTS idx_commands_timestamp ON commands(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
"""

MIGRATIONS = [
    # V1: Initial schema (above)
    SCHEMA_SQL,
]
