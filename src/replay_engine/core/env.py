"""Deterministic environment for replay.

Env captures all nondeterministic inputs required for replay:
- Time
- Randomness seeds
- External IO results

This ensures that given the same Env, command execution produces
identical results across runs.
"""

from __future__ import annotations

import json
import random
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterator


@dataclass(frozen=True)
class Env:
    """Deterministic environment for replay.

    Captures all nondeterministic inputs needed to replay a command.
    When replaying, the same Env ensures identical execution.

    Attributes:
        now: The current time for this execution.
        rand_seed: Seed for random number generation.
        external_results: Pre-captured results of external calls.
    """

    now: datetime
    rand_seed: int = 0
    external_results: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "now": self.now.isoformat(),
            "rand_seed": self.rand_seed,
            "external_results": self.external_results,
        }

    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.to_dict())

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Env:
        """Deserialize from dictionary."""
        return cls(
            now=datetime.fromisoformat(data["now"]),
            rand_seed=data.get("rand_seed", 0),
            external_results=data.get("external_results", {}),
        )

    @classmethod
    def from_json(cls, json_str: str) -> Env:
        """Deserialize from JSON string."""
        return cls.from_dict(json.loads(json_str))

    @classmethod
    def capture(cls, rand_seed: int | None = None) -> Env:
        """Capture current environment for recording.

        Args:
            rand_seed: Optional seed. If None, generates a random one.

        Returns:
            New Env with captured values.
        """
        return cls(
            now=datetime.now(),
            rand_seed=rand_seed if rand_seed is not None else random.randint(0, 2**32 - 1),
        )


# Context variable for current environment
_current_env: ContextVar[Env | None] = ContextVar("current_env", default=None)


def get_current_env() -> Env:
    """Get the current deterministic environment.

    Returns:
        The current Env.

    Raises:
        RuntimeError: If not inside a deterministic context.
    """
    env = _current_env.get()
    if env is None:
        raise RuntimeError(
            "No deterministic environment set. "
            "Use 'with deterministic_context(env):' to set one."
        )
    return env


@contextmanager
def deterministic_context(env: Env) -> Iterator[Env]:
    """Context manager for deterministic execution.

    All code inside this context will use the provided Env
    for time and randomness.

    Args:
        env: The environment to use.

    Yields:
        The environment.

    Example:
        >>> env = Env(now=datetime(2025, 1, 1), rand_seed=42)
        >>> with deterministic_context(env):
        ...     clock = DeterministicClock()
        ...     print(clock.now())
        2025-01-01 00:00:00
    """
    token = _current_env.set(env)
    try:
        yield env
    finally:
        _current_env.reset(token)


class DeterministicClock:
    """Clock that returns deterministic time.

    Uses the current Env's time instead of system time.
    Always use this instead of datetime.now() in deterministic code.
    """

    def now(self) -> datetime:
        """Get current time from environment.

        Returns:
            The time from the current Env.
        """
        return get_current_env().now

    def today(self) -> datetime:
        """Get today's date from environment.

        Returns:
            Date portion of current time.
        """
        return self.now().replace(hour=0, minute=0, second=0, microsecond=0)


class DeterministicRandom:
    """Random number generator with deterministic seeding.

    Uses the current Env's seed for reproducible randomness.
    Always use this instead of random module in deterministic code.
    """

    def __init__(self) -> None:
        self._rng: random.Random | None = None

    def _get_rng(self) -> random.Random:
        """Get or create the seeded RNG."""
        if self._rng is None:
            env = get_current_env()
            self._rng = random.Random(env.rand_seed)
        return self._rng

    def random(self) -> float:
        """Get a random float in [0.0, 1.0)."""
        return self._get_rng().random()

    def randint(self, a: int, b: int) -> int:
        """Get a random integer in [a, b]."""
        return self._get_rng().randint(a, b)

    def choice(self, seq: list[Any]) -> Any:
        """Choose a random element from a non-empty sequence."""
        return self._get_rng().choice(seq)

    def shuffle(self, seq: list[Any]) -> None:
        """Shuffle a list in place."""
        self._get_rng().shuffle(seq)

    def sample(self, population: list[Any], k: int) -> list[Any]:
        """Choose k unique random elements."""
        return self._get_rng().sample(population, k)

    def uuid(self) -> str:
        """Generate a deterministic UUID-like string."""
        # Generate a UUID-like string from random bytes
        parts = [
            format(self.randint(0, 0xFFFFFFFF), "08x"),
            format(self.randint(0, 0xFFFF), "04x"),
            format(self.randint(0, 0xFFFF), "04x"),
            format(self.randint(0, 0xFFFF), "04x"),
            format(self.randint(0, 0xFFFFFFFFFFFF), "012x"),
        ]
        return "-".join(parts)


# Convenience instances
clock = DeterministicClock()
rng = DeterministicRandom()
