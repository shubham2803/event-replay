"""Prometheus metrics for observability.

Provides derived metrics only - no event payloads, no replay dependency.
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST


# Command metrics
commands_total = Counter(
    "replay_engine_commands_total",
    "Total commands processed",
    ["command_type", "status"],
)

command_duration_seconds = Histogram(
    "replay_engine_command_duration_seconds",
    "Command processing duration",
    ["command_type"],
    buckets=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0],
)

# Event metrics
events_total = Counter(
    "replay_engine_events_total",
    "Total events produced",
    ["event_type"],
)

# Invariant metrics
invariant_checks_total = Counter(
    "replay_engine_invariant_checks_total",
    "Total invariant checks",
    ["invariant_name", "result"],
)

invariant_violations_total = Counter(
    "replay_engine_invariant_violations_total",
    "Total invariant violations",
    ["invariant_name", "severity"],
)

# Replay metrics
replays_total = Counter(
    "replay_engine_replays_total",
    "Total replay operations",
    ["mode", "status"],
)

replay_commands_total = Counter(
    "replay_engine_replay_commands_total",
    "Commands processed during replay",
    ["status"],
)

replay_duration_seconds = Histogram(
    "replay_engine_replay_duration_seconds",
    "Replay operation duration",
    ["mode"],
    buckets=[0.1, 0.5, 1.0, 5.0, 10.0, 30.0, 60.0],
)

# Store metrics
store_commands_count = Gauge(
    "replay_engine_store_commands",
    "Number of commands in store",
)

store_events_count = Gauge(
    "replay_engine_store_events",
    "Number of events in store",
)


class Metrics:
    """Metrics helper class."""

    @staticmethod
    def record_command(command_type: str, status: str, duration_seconds: float) -> None:
        """Record a command execution."""
        commands_total.labels(command_type=command_type, status=status).inc()
        command_duration_seconds.labels(command_type=command_type).observe(duration_seconds)

    @staticmethod
    def record_event(event_type: str) -> None:
        """Record an event production."""
        events_total.labels(event_type=event_type).inc()

    @staticmethod
    def record_invariant_check(name: str, passed: bool) -> None:
        """Record an invariant check."""
        result = "passed" if passed else "failed"
        invariant_checks_total.labels(invariant_name=name, result=result).inc()

    @staticmethod
    def record_invariant_violation(name: str, severity: str) -> None:
        """Record an invariant violation."""
        invariant_violations_total.labels(invariant_name=name, severity=severity).inc()

    @staticmethod
    def record_replay(mode: str, status: str, duration_seconds: float) -> None:
        """Record a replay operation."""
        replays_total.labels(mode=mode, status=status).inc()
        replay_duration_seconds.labels(mode=mode).observe(duration_seconds)

    @staticmethod
    def record_replay_command(status: str) -> None:
        """Record a command during replay."""
        replay_commands_total.labels(status=status).inc()

    @staticmethod
    def update_store_counts(commands: int, events: int) -> None:
        """Update store gauge metrics."""
        store_commands_count.set(commands)
        store_events_count.set(events)

    @staticmethod
    def get_metrics() -> bytes:
        """Get metrics in Prometheus format."""
        return generate_latest()

    @staticmethod
    def get_content_type() -> str:
        """Get content type for metrics response."""
        return CONTENT_TYPE_LATEST
