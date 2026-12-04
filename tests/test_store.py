"""Tests for event store."""

from datetime import datetime

import pytest

from replay_engine.core.command import Command
from replay_engine.core.env import Env
from replay_engine.core.event import Event
from replay_engine.store.repository import EventStore
from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class StoreTestCommand(Command):
    """Test command for store tests."""

    data: str


@dataclass(frozen=True, kw_only=True)
class StoreTestEvent(Event):
    """Test event for store tests."""

    value: int


class TestEventStore:
    """Test SQLite event store."""

    def test_in_memory_store(self) -> None:
        store = EventStore(":memory:")
        assert store.count_commands() == 0
        store.close()

    def test_append_and_get_command(self) -> None:
        store = EventStore(":memory:")
        cmd = StoreTestCommand(data="test", correlation_id="corr-1")
        env = Env(now=datetime(2025, 6, 15), rand_seed=42)

        store.append_command(cmd, env)
        stored = store.get_command(cmd.command_id)

        assert stored is not None
        assert stored.id == cmd.command_id
        assert stored.correlation_id == "corr-1"
        assert stored.env.rand_seed == 42
        store.close()

    def test_append_and_get_events(self) -> None:
        store = EventStore(":memory:")
        cmd = StoreTestCommand(data="test")
        env = Env(now=datetime.now(), rand_seed=1)
        store.append_command(cmd, env)

        events = [
            StoreTestEvent(value=1).with_causation(cmd.command_id, 0),
            StoreTestEvent(value=2).with_causation(cmd.command_id, 1),
        ]
        store.append_events(events)

        stored_events = store.get_events_for_command(cmd.command_id)

        assert len(stored_events) == 2
        assert stored_events[0].sequence == 0
        assert stored_events[1].sequence == 1
        store.close()

    def test_get_commands_by_correlation(self) -> None:
        store = EventStore(":memory:")
        env = Env(now=datetime.now(), rand_seed=1)

        cmd1 = StoreTestCommand(data="a", correlation_id="flow-1")
        cmd2 = StoreTestCommand(data="b", correlation_id="flow-1")
        cmd3 = StoreTestCommand(data="c", correlation_id="flow-2")

        store.append_command(cmd1, env)
        store.append_command(cmd2, env)
        store.append_command(cmd3, env)

        flow1_cmds = store.get_commands_by_correlation("flow-1")
        flow2_cmds = store.get_commands_by_correlation("flow-2")

        assert len(flow1_cmds) == 2
        assert len(flow2_cmds) == 1
        store.close()

    def test_get_all_commands_ordered(self) -> None:
        store = EventStore(":memory:")

        cmd1 = StoreTestCommand(data="first", timestamp=datetime(2025, 1, 1))
        cmd2 = StoreTestCommand(data="second", timestamp=datetime(2025, 1, 2))
        env = Env(now=datetime.now(), rand_seed=1)

        store.append_command(cmd1, env)
        store.append_command(cmd2, env)

        all_cmds = store.get_all_commands()

        assert len(all_cmds) == 2
        assert all_cmds[0].timestamp < all_cmds[1].timestamp
        store.close()

    def test_store_stats(self) -> None:
        store = EventStore(":memory:")
        env = Env(now=datetime.now(), rand_seed=1)

        cmd = StoreTestCommand(data="test")
        store.append_command(cmd, env)

        events = [StoreTestEvent(value=i).with_causation(cmd.command_id, i) for i in range(3)]
        store.append_events(events)

        stats = store.get_stats()

        assert stats["command_count"] == 1
        assert stats["event_count"] == 3
        store.close()

    def test_clear_store(self) -> None:
        store = EventStore(":memory:")
        env = Env(now=datetime.now(), rand_seed=1)
        cmd = StoreTestCommand(data="test")
        store.append_command(cmd, env)

        store.clear()

        assert store.count_commands() == 0
        assert store.count_events() == 0
        store.close()
