"""Tests for replay engine."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest

from replay_engine.core.command import Command
from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.event import Event
from replay_engine.core.state import State, StateProjector
from replay_engine.replay.engine import ReplayEngine, ReplayStatus
from replay_engine.store.repository import EventStore


# ===================
# Test Domain
# ===================


@dataclass(frozen=True, kw_only=True)
class AddValue(Command):
    """Command to add a value."""

    value: int


@dataclass(frozen=True, kw_only=True)
class ValueAdded(Event):
    """Event when value is added."""

    value: int
    new_total: int


@dataclass
class TotalState(State):
    """State tracking a total."""

    total: int = 0

    def apply(self, event: Event) -> None:
        if isinstance(event, ValueAdded):
            self.total = event.new_total


def add_value_handler(
    command: Command,
    env: Env,
    state: TotalState,
) -> list[Event]:
    """Handler for AddValue command."""
    if isinstance(command, AddValue):
        new_total = state.total + command.value
        return [ValueAdded(value=command.value, new_total=new_total, timestamp=env.now)]
    return []


def invariant_checker(state: TotalState) -> list[str]:
    """Check that total is not negative."""
    if state.total < 0:
        return [f"Total is negative: {state.total}"]
    return []


# ===================
# Tests
# ===================


class TestReplayEngine:
    """Test replay engine functionality."""

    def setup_method(self) -> None:
        """Set up test fixtures."""
        self.store = EventStore(":memory:")
        self.engine = ReplayEngine(
            store=self.store,
            handler=add_value_handler,
            state_factory=TotalState,
            invariant_checker=invariant_checker,
        )

    def teardown_method(self) -> None:
        """Clean up."""
        self.store.close()

    def _execute_command(self, cmd: AddValue, env: Env) -> list[Event]:
        """Execute a command and record it."""
        state = TotalState()
        projector = StateProjector(state)

        # Get previous events to build state
        for stored_cmd in self.store.get_all_commands():
            events = [e.to_event() for e in self.store.get_events_for_command(stored_cmd.id)]
            projector.apply_many(events)

        with deterministic_context(env):
            events = add_value_handler(cmd, env, projector.state)
            events = [e.with_causation(cmd.command_id, i) for i, e in enumerate(events)]

        self.store.append_command(cmd, env)
        self.store.append_events(events)
        return events

    def test_replay_single_command(self) -> None:
        env = Env(now=datetime(2025, 6, 15, 10, 0, 0), rand_seed=42)
        cmd = AddValue(value=10, correlation_id="test")
        self._execute_command(cmd, env)

        result = self.engine.replay_all()

        assert result.success
        assert result.commands_replayed == 1
        assert result.commands_succeeded == 1

    def test_replay_multiple_commands(self) -> None:
        env1 = Env(now=datetime(2025, 6, 15, 10, 0, 0), rand_seed=1)
        env2 = Env(now=datetime(2025, 6, 15, 10, 1, 0), rand_seed=2)
        env3 = Env(now=datetime(2025, 6, 15, 10, 2, 0), rand_seed=3)

        self._execute_command(AddValue(value=5), env1)
        self._execute_command(AddValue(value=10), env2)
        self._execute_command(AddValue(value=15), env3)

        result = self.engine.replay_all()

        assert result.success
        assert result.commands_replayed == 3
        assert result.commands_succeeded == 3

    def test_replay_by_correlation_id(self) -> None:
        env1 = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)
        env2 = Env(now=datetime(2025, 6, 15, 10, 1), rand_seed=2)
        env3 = Env(now=datetime(2025, 6, 15, 10, 2), rand_seed=3)

        self._execute_command(AddValue(value=5, correlation_id="flow-A"), env1)
        self._execute_command(AddValue(value=10, correlation_id="flow-B"), env2)
        self._execute_command(AddValue(value=15, correlation_id="flow-A"), env3)

        result = self.engine.replay_by_correlation("flow-A")

        assert result.commands_replayed == 2

    def test_replay_detects_invariant_violation(self) -> None:
        # Create a scenario where total goes negative
        # We need to manipulate the recorded events to simulate a bug
        env = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)
        cmd = AddValue(value=10)

        # Record command with manipulated events
        self.store.append_command(cmd, env)

        # Manually insert event with negative total (simulating bug)
        bad_event = ValueAdded(
            value=10,
            new_total=-5,  # Bug: should be 10
            timestamp=env.now,
        ).with_causation(cmd.command_id, 0)
        self.store.append_events([bad_event])

        # Replay should detect divergence (not invariant violation here)
        result = self.engine.replay_all()

        # The actual replayed events will have correct total
        # So there will be divergence between recorded and replayed
        assert result.status == ReplayStatus.DIVERGENCE

    def test_replay_until_failure(self) -> None:
        env1 = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)
        env2 = Env(now=datetime(2025, 6, 15, 10, 1), rand_seed=2)

        self._execute_command(AddValue(value=5), env1)
        self._execute_command(AddValue(value=10), env2)

        result = self.engine.replay_until_failure()

        assert result.success
        assert result.commands_replayed == 2
