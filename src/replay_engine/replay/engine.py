"""Replay engine for deterministic command replay.

The replay engine loads recorded commands and environments,
re-executes them deterministically, and validates the results
against recorded events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Protocol

from replay_engine.core.command import Command
from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.event import Event
from replay_engine.core.state import State, StateProjector
from replay_engine.store.repository import EventStore, StoredCommand


class ReplayStatus(Enum):
    """Status of a replay operation."""

    SUCCESS = "success"
    DIVERGENCE = "divergence"
    INVARIANT_FAILURE = "invariant_failure"
    ERROR = "error"


@dataclass
class CommandResult:
    """Result of replaying a single command."""

    command_id: str
    command_type: str
    status: ReplayStatus
    recorded_events: list[Event]
    replayed_events: list[Event]
    divergence: list[str] = field(default_factory=list)
    error: str | None = None
    invariant_violations: list[str] = field(default_factory=list)


@dataclass
class ReplayResult:
    """Result of a full replay operation."""

    status: ReplayStatus
    commands_replayed: int
    commands_succeeded: int
    commands_failed: int
    results: list[CommandResult] = field(default_factory=list)
    first_failure: CommandResult | None = None
    duration_ms: float = 0.0

    @property
    def success(self) -> bool:
        return self.status == ReplayStatus.SUCCESS


class CommandHandler(Protocol):
    """Protocol for command handlers.

    A command handler takes a command and environment,
    and returns a list of events.
    """

    def __call__(self, command: Command, env: Env, state: State) -> list[Event]: ...


@dataclass
class ReplayEngine:
    """Engine for replaying recorded commands.

    Supports multiple replay modes:
    - Full replay: Replay all commands from start
    - Partial replay: Replay commands by correlation ID
    - Replay until failure: Stop at first invariant violation

    Example:
        >>> engine = ReplayEngine(store, handler, state_factory)
        >>> result = engine.replay_all()
        >>> if not result.success:
        ...     print(f"Failed at: {result.first_failure.command_id}")
    """

    store: EventStore
    handler: CommandHandler
    state_factory: Callable[[], State]
    invariant_checker: Callable[[State], list[str]] | None = None

    def replay_all(self) -> ReplayResult:
        """Replay all commands from the store.

        Returns:
            ReplayResult with full details.
        """
        commands = self.store.get_all_commands()
        return self._replay_commands(commands)

    def replay_by_correlation(self, correlation_id: str) -> ReplayResult:
        """Replay commands matching a correlation ID.

        Args:
            correlation_id: The correlation ID to filter by.

        Returns:
            ReplayResult with details for matching commands.
        """
        commands = self.store.get_commands_by_correlation(correlation_id)
        return self._replay_commands(commands)

    def replay_until_failure(self) -> ReplayResult:
        """Replay commands until first failure.

        Returns:
            ReplayResult stopping at first failure.
        """
        commands = self.store.get_all_commands()
        return self._replay_commands(commands, stop_on_failure=True)

    def replay_single(self, command_id: str) -> CommandResult:
        """Replay a single command.

        Args:
            command_id: The command ID to replay.

        Returns:
            CommandResult for this command.

        Raises:
            ValueError: If command not found.
        """
        stored = self.store.get_command(command_id)
        if not stored:
            raise ValueError(f"Command not found: {command_id}")

        state = self.state_factory()
        projector = StateProjector(state)

        # Apply all prior events to build up state
        all_commands = self.store.get_all_commands()
        for cmd in all_commands:
            if cmd.id == command_id:
                break
            events = [e.to_event() for e in self.store.get_events_for_command(cmd.id)]
            projector.apply_many(events)

        return self._replay_command(stored, projector)

    def _replay_commands(
        self,
        commands: list[StoredCommand],
        stop_on_failure: bool = False,
    ) -> ReplayResult:
        """Internal method to replay a list of commands."""
        start_time = datetime.now()
        results: list[CommandResult] = []
        first_failure: CommandResult | None = None

        state = self.state_factory()
        projector = StateProjector(state)

        succeeded = 0
        failed = 0

        for stored_cmd in commands:
            result = self._replay_command(stored_cmd, projector)
            results.append(result)

            if result.status == ReplayStatus.SUCCESS:
                succeeded += 1
                # Apply replayed events to state for next command
                projector.apply_many(result.replayed_events)
            else:
                failed += 1
                if first_failure is None:
                    first_failure = result
                if stop_on_failure:
                    break

        duration_ms = (datetime.now() - start_time).total_seconds() * 1000

        overall_status = ReplayStatus.SUCCESS if failed == 0 else ReplayStatus.DIVERGENCE
        if first_failure and first_failure.invariant_violations:
            overall_status = ReplayStatus.INVARIANT_FAILURE

        return ReplayResult(
            status=overall_status,
            commands_replayed=len(results),
            commands_succeeded=succeeded,
            commands_failed=failed,
            results=results,
            first_failure=first_failure,
            duration_ms=duration_ms,
        )

    def _replay_command(
        self,
        stored: StoredCommand,
        projector: StateProjector[State],
    ) -> CommandResult:
        """Replay a single command and compare results."""
        command = stored.to_command()
        env = stored.env

        # Get recorded events
        recorded_events = [e.to_event() for e in self.store.get_events_for_command(stored.id)]

        # Replay within deterministic context
        try:
            with deterministic_context(env):
                replayed_events = self.handler(command, env, projector.state)

                # Assign causation info to replayed events
                replayed_events = [
                    e.with_causation(command.command_id, i)
                    for i, e in enumerate(replayed_events)
                ]

        except Exception as e:
            return CommandResult(
                command_id=stored.id,
                command_type=stored.type,
                status=ReplayStatus.ERROR,
                recorded_events=recorded_events,
                replayed_events=[],
                error=str(e),
            )

        # Compare events
        divergence = self._compare_events(recorded_events, replayed_events)

        # Check invariants if checker provided
        invariant_violations: list[str] = []
        if self.invariant_checker:
            # Temporarily apply replayed events to check invariants
            temp_state = projector.state.copy()
            temp_projector = StateProjector(temp_state)
            temp_projector.apply_many(replayed_events)
            invariant_violations = self.invariant_checker(temp_projector.state)

        if invariant_violations:
            status = ReplayStatus.INVARIANT_FAILURE
        elif divergence:
            status = ReplayStatus.DIVERGENCE
        else:
            status = ReplayStatus.SUCCESS

        return CommandResult(
            command_id=stored.id,
            command_type=stored.type,
            status=status,
            recorded_events=recorded_events,
            replayed_events=replayed_events,
            divergence=divergence,
            invariant_violations=invariant_violations,
        )

    def _compare_events(
        self,
        recorded: list[Event],
        replayed: list[Event],
    ) -> list[str]:
        """Compare recorded vs replayed events.

        Returns list of divergence descriptions.
        """
        divergences: list[str] = []

        if len(recorded) != len(replayed):
            divergences.append(
                f"Event count mismatch: recorded {len(recorded)}, replayed {len(replayed)}"
            )
            return divergences

        for i, (rec, rep) in enumerate(zip(recorded, replayed)):
            if rec._type != rep._type:
                divergences.append(
                    f"Event {i} type mismatch: recorded {rec._type}, replayed {rep._type}"
                )
            else:
                # Compare payloads (excluding IDs and timestamps)
                rec_data = rec.to_dict()
                rep_data = rep.to_dict()

                # Remove fields that are expected to differ
                for key in ["event_id", "timestamp", "_type", "command_id", "sequence"]:
                    rec_data.pop(key, None)
                    rep_data.pop(key, None)

                if rec_data != rep_data:
                    divergences.append(
                        f"Event {i} payload mismatch: {rec_data} vs {rep_data}"
                    )

        return divergences


def create_invariant_checker(
    invariants: list[Callable[[State], str | None]],
) -> Callable[[State], list[str]]:
    """Create an invariant checker from a list of invariant functions.

    Args:
        invariants: List of functions that return error message or None.

    Returns:
        A checker function that returns all violations.
    """

    def checker(state: State) -> list[str]:
        violations = []
        for inv in invariants:
            result = inv(state)
            if result:
                violations.append(result)
        return violations

    return checker
