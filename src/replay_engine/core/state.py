"""State management for deterministic replay.

State is a materialized projection derived from events.
It is never mutated directly by commands - only rebuilt by replaying events.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from replay_engine.core.event import Event

S = TypeVar("S", bound="State")


@dataclass
class State(ABC):
    """Base class for domain state.

    State represents the current materialized view of the domain,
    derived entirely from events. It should be:

    - Never mutated directly by commands
    - Rebuilt by replaying events
    - Disposable and reproducible
    """

    @abstractmethod
    def apply(self, event: Event) -> None:
        """Apply an event to mutate state.

        This method defines how events transform state.
        It should be pure - given the same state and event,
        the result should always be the same.

        Args:
            event: The event to apply.
        """
        ...

    def copy(self: S) -> S:
        """Create a deep copy of this state."""
        return deepcopy(self)


@dataclass
class StateProjector(Generic[S]):
    """Projects events into state.

    The projector maintains the current state and applies events to it.
    It can be used to:
    - Build state from scratch by replaying all events
    - Update state incrementally as new events arrive
    - Create snapshots for faster replay

    Attributes:
        state: The current projected state.
        version: Number of events applied (for optimistic concurrency).
    """

    state: S
    version: int = 0
    _applied_event_ids: set[str] = field(default_factory=set)

    def apply(self, event: Event) -> None:
        """Apply a single event to the state.

        Args:
            event: The event to apply.
        """
        # Idempotency check
        if event.event_id in self._applied_event_ids:
            return

        self.state.apply(event)
        self._applied_event_ids.add(event.event_id)
        self.version += 1

    def apply_many(self, events: list[Event]) -> None:
        """Apply multiple events in order.

        Args:
            events: List of events to apply.
        """
        for event in events:
            self.apply(event)

    def snapshot(self) -> tuple[S, int]:
        """Create a snapshot of current state.

        Returns:
            Tuple of (state copy, version).
        """
        return (self.state.copy(), self.version)

    @classmethod
    def from_snapshot(cls, state: S, version: int) -> StateProjector[S]:
        """Restore projector from a snapshot.

        Args:
            state: The snapshotted state.
            version: The version at snapshot time.

        Returns:
            New projector instance.
        """
        return cls(state=state, version=version)

    def reset(self, initial_state: S) -> None:
        """Reset to initial state.

        Args:
            initial_state: The state to reset to.
        """
        self.state = initial_state
        self.version = 0
        self._applied_event_ids.clear()


@dataclass
class AggregateRoot(State):
    """Base class for aggregate roots.

    An aggregate root is a cluster of domain objects that can be treated
    as a single unit for data changes. It owns a unique ID and maintains
    its own invariants.

    Attributes:
        id: Unique identifier for this aggregate.
    """

    id: str = ""

    def apply(self, event: Event) -> None:
        """Apply an event. Override in subclass."""
        pass


def rebuild_state(state_factory: type[S], events: list[Event]) -> S:
    """Rebuild state from a sequence of events.

    This is a convenience function for replaying all events
    to reconstruct the current state.

    Args:
        state_factory: The state class to instantiate.
        events: List of events to replay.

    Returns:
        The rebuilt state.
    """
    state = state_factory()
    projector = StateProjector(state=state)
    projector.apply_many(events)
    return projector.state


def diff_states(old_state: dict[str, Any], new_state: dict[str, Any]) -> dict[str, Any]:
    """Compute difference between two state dictionaries.

    Useful for debugging state changes.

    Args:
        old_state: The previous state.
        new_state: The current state.

    Returns:
        Dictionary of changes with 'added', 'removed', 'changed' keys.
    """
    diff: dict[str, Any] = {"added": {}, "removed": {}, "changed": {}}

    all_keys = set(old_state.keys()) | set(new_state.keys())

    for key in all_keys:
        if key not in old_state:
            diff["added"][key] = new_state[key]
        elif key not in new_state:
            diff["removed"][key] = old_state[key]
        elif old_state[key] != new_state[key]:
            diff["changed"][key] = {"from": old_state[key], "to": new_state[key]}

    return diff
