"""SQLite event store repository.

Provides persistent storage for commands and events.
Designed for portability and zero-setup operation.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from replay_engine.core.command import Command, CommandRegistry
from replay_engine.core.env import Env
from replay_engine.core.event import Event, EventRegistry
from replay_engine.store.schema import SCHEMA_SQL


@dataclass
class StoredCommand:
    """A command as stored in the database."""

    id: str
    type: str
    payload: dict[str, Any]
    env: Env
    correlation_id: str | None
    timestamp: datetime

    def to_command(self) -> Command:
        """Reconstruct the command from stored data."""
        data = self.payload.copy()
        data["_type"] = self.type
        return CommandRegistry.deserialize(data)


@dataclass
class StoredEvent:
    """An event as stored in the database."""

    id: str
    type: str
    payload: dict[str, Any]
    command_id: str
    sequence: int
    timestamp: datetime

    def to_event(self) -> Event:
        """Reconstruct the event from stored data."""
        data = self.payload.copy()
        data["_type"] = self.type
        return EventRegistry.deserialize(data)


class EventStore:
    """SQLite-based event store.

    Provides append-only storage for commands and events.
    Supports lookup by ID and correlation ID.

    Example:
        >>> store = EventStore("./events.db")
        >>> store.append_command(command, env)
        >>> store.append_events(command.command_id, events)
    """

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        """Initialize the event store.

        Args:
            db_path: Path to SQLite database file, or ":memory:" for in-memory.
        """
        self.db_path = Path(db_path) if db_path != ":memory:" else db_path
        self._conn: sqlite3.Connection | None = None
        self._initialize()

    def _initialize(self) -> None:
        """Initialize database schema."""
        conn = self._get_connection()
        conn.executescript(SCHEMA_SQL)
        conn.commit()

    def _get_connection(self) -> sqlite3.Connection:
        """Get or create database connection."""
        if self._conn is None:
            self._conn = sqlite3.connect(
                str(self.db_path) if isinstance(self.db_path, Path) else self.db_path
            )
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        """Close the database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # ===================
    # Command Operations
    # ===================

    def append_command(self, command: Command, env: Env) -> None:
        """Append a command to the store.

        Args:
            command: The command to store.
            env: The environment captured when command was executed.
        """
        conn = self._get_connection()
        conn.execute(
            """
            INSERT INTO commands (id, type, payload, env, correlation_id, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                command.command_id,
                command._type,
                command.to_json(),
                env.to_json(),
                command.correlation_id,
                command.timestamp.isoformat(),
            ),
        )
        conn.commit()

    def get_command(self, command_id: str) -> StoredCommand | None:
        """Get a command by ID.

        Args:
            command_id: The command ID.

        Returns:
            StoredCommand or None if not found.
        """
        conn = self._get_connection()
        row = conn.execute(
            "SELECT * FROM commands WHERE id = ?", (command_id,)
        ).fetchone()

        if not row:
            return None

        return StoredCommand(
            id=row["id"],
            type=row["type"],
            payload=json.loads(row["payload"]),
            env=Env.from_json(row["env"]),
            correlation_id=row["correlation_id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
        )

    def get_all_commands(self) -> list[StoredCommand]:
        """Get all commands in timestamp order.

        Returns:
            List of stored commands.
        """
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM commands ORDER BY timestamp ASC"
        ).fetchall()

        return [
            StoredCommand(
                id=row["id"],
                type=row["type"],
                payload=json.loads(row["payload"]),
                env=Env.from_json(row["env"]),
                correlation_id=row["correlation_id"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
            )
            for row in rows
        ]

    def get_commands_by_correlation(self, correlation_id: str) -> list[StoredCommand]:
        """Get commands by correlation ID.

        Args:
            correlation_id: The correlation ID to search for.

        Returns:
            List of commands with matching correlation ID.
        """
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM commands WHERE correlation_id = ? ORDER BY timestamp ASC",
            (correlation_id,),
        ).fetchall()

        return [
            StoredCommand(
                id=row["id"],
                type=row["type"],
                payload=json.loads(row["payload"]),
                env=Env.from_json(row["env"]),
                correlation_id=row["correlation_id"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
            )
            for row in rows
        ]

    def count_commands(self) -> int:
        """Get total number of commands."""
        conn = self._get_connection()
        row = conn.execute("SELECT COUNT(*) as count FROM commands").fetchone()
        return row["count"] if row else 0

    # =================
    # Event Operations
    # =================

    def append_events(self, events: list[Event]) -> None:
        """Append events to the store.

        Args:
            events: List of events to store.
        """
        conn = self._get_connection()
        for event in events:
            conn.execute(
                """
                INSERT INTO events (id, type, payload, command_id, sequence, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event._type,
                    event.to_json(),
                    event.command_id,
                    event.sequence,
                    event.timestamp.isoformat(),
                ),
            )
        conn.commit()

    def get_events_for_command(self, command_id: str) -> list[StoredEvent]:
        """Get all events for a command.

        Args:
            command_id: The command ID.

        Returns:
            List of events in sequence order.
        """
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM events WHERE command_id = ? ORDER BY sequence ASC",
            (command_id,),
        ).fetchall()

        return [
            StoredEvent(
                id=row["id"],
                type=row["type"],
                payload=json.loads(row["payload"]),
                command_id=row["command_id"],
                sequence=row["sequence"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
            )
            for row in rows
        ]

    def get_all_events(self) -> list[StoredEvent]:
        """Get all events in timestamp order.

        Returns:
            List of all stored events.
        """
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT * FROM events ORDER BY timestamp ASC, sequence ASC"
        ).fetchall()

        return [
            StoredEvent(
                id=row["id"],
                type=row["type"],
                payload=json.loads(row["payload"]),
                command_id=row["command_id"],
                sequence=row["sequence"],
                timestamp=datetime.fromisoformat(row["timestamp"]),
            )
            for row in rows
        ]

    def count_events(self) -> int:
        """Get total number of events."""
        conn = self._get_connection()
        row = conn.execute("SELECT COUNT(*) as count FROM events").fetchone()
        return row["count"] if row else 0

    # =================
    # Utility Methods
    # =================

    def clear(self) -> None:
        """Clear all data from the store."""
        conn = self._get_connection()
        conn.execute("DELETE FROM events")
        conn.execute("DELETE FROM commands")
        conn.commit()

    def get_stats(self) -> dict[str, Any]:
        """Get store statistics.

        Returns:
            Dictionary with command_count, event_count, etc.
        """
        return {
            "command_count": self.count_commands(),
            "event_count": self.count_events(),
            "db_path": str(self.db_path),
        }
