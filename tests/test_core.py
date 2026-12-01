"""Tests for core components."""

from dataclasses import dataclass
from datetime import datetime

import pytest

from replay_engine.core.command import Command, CommandRegistry
from replay_engine.core.env import (
    DeterministicClock,
    DeterministicRandom,
    Env,
    deterministic_context,
)
from replay_engine.core.event import Event, EventRegistry
from replay_engine.core.state import State, StateProjector


# ===================
# Test Commands
# ===================


@dataclass(frozen=True, kw_only=True)
class TestCommand(Command):
    """Test command for unit tests."""

    value: str


class TestCommandSerialization:
    """Test command serialization."""

    def test_command_to_dict(self) -> None:
        cmd = TestCommand(value="test", correlation_id="corr-1")

        data = cmd.to_dict()

        assert data["value"] == "test"
        assert data["correlation_id"] == "corr-1"
        assert "_type" in data

    def test_command_to_json(self) -> None:
        cmd = TestCommand(value="hello")

        json_str = cmd.to_json()

        assert "hello" in json_str
        assert "TestCommand" in json_str

    def test_command_registry_deserialize(self) -> None:
        cmd = TestCommand(value="roundtrip")
        data = cmd.to_dict()

        restored = CommandRegistry.deserialize(data)

        assert isinstance(restored, TestCommand)
        assert restored.value == "roundtrip"

    def test_command_from_json(self) -> None:
        cmd = TestCommand(value="json_test")
        json_str = cmd.to_json()

        restored = CommandRegistry.from_json(json_str)

        assert isinstance(restored, TestCommand)
        assert restored.value == "json_test"


# ===================
# Test Events
# ===================


@dataclass(frozen=True, kw_only=True)
class TestEvent(Event):
    """Test event for unit tests."""

    data: str


class TestEventSerialization:
    """Test event serialization."""

    def test_event_to_dict(self) -> None:
        event = TestEvent(data="test_data")

        data = event.to_dict()

        assert data["data"] == "test_data"
        assert "_type" in data

    def test_event_with_causation(self) -> None:
        event = TestEvent(data="causal")

        linked = event.with_causation(command_id="cmd-1", sequence=0)

        assert linked.command_id == "cmd-1"
        assert linked.sequence == 0
        assert linked.data == "causal"


# ===================
# Test State
# ===================


@dataclass
class CounterState(State):
    """Simple counter state for testing."""

    count: int = 0

    def apply(self, event: Event) -> None:
        if isinstance(event, TestEvent):
            self.count += 1


class TestStateProjector:
    """Test state projection."""

    def test_apply_event(self) -> None:
        state = CounterState()
        projector = StateProjector(state)

        projector.apply(TestEvent(data="one"))
        projector.apply(TestEvent(data="two"))

        assert projector.state.count == 2
        assert projector.version == 2

    def test_idempotent_apply(self) -> None:
        state = CounterState()
        projector = StateProjector(state)

        event = TestEvent(data="once", event_id="same-id")
        projector.apply(event)
        projector.apply(event)  # Same ID, should be ignored

        assert projector.state.count == 1
        assert projector.version == 1


# ===================
# Test Env
# ===================


class TestDeterministicEnv:
    """Test deterministic environment."""

    def test_env_capture(self) -> None:
        env = Env.capture(rand_seed=42)

        assert env.rand_seed == 42
        assert env.now is not None

    def test_env_serialization(self) -> None:
        env = Env(now=datetime(2025, 6, 15, 10, 0, 0), rand_seed=123)

        data = env.to_dict()
        restored = Env.from_dict(data)

        assert restored.now == env.now
        assert restored.rand_seed == 123

    def test_deterministic_context(self) -> None:
        env = Env(now=datetime(2025, 1, 1, 12, 0, 0), rand_seed=999)

        with deterministic_context(env):
            clock = DeterministicClock()
            assert clock.now() == datetime(2025, 1, 1, 12, 0, 0)

    def test_deterministic_random(self) -> None:
        env = Env(now=datetime.now(), rand_seed=42)

        with deterministic_context(env):
            rng1 = DeterministicRandom()
            values1 = [rng1.randint(0, 100) for _ in range(5)]

        with deterministic_context(env):
            rng2 = DeterministicRandom()
            values2 = [rng2.randint(0, 100) for _ in range(5)]

        assert values1 == values2

    def test_different_seeds_different_values(self) -> None:
        env1 = Env(now=datetime.now(), rand_seed=1)
        env2 = Env(now=datetime.now(), rand_seed=2)

        with deterministic_context(env1):
            rng1 = DeterministicRandom()
            val1 = rng1.randint(0, 1000000)

        with deterministic_context(env2):
            rng2 = DeterministicRandom()
            val2 = rng2.randint(0, 1000000)

        assert val1 != val2
