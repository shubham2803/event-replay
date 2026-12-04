"""Celery adapter for replay engine.

Captures Celery task lifecycle as commands for deterministic replay.
This is NOT auto-instrumentation - tasks must explicitly use the decorators.

Captured Commands:
    - EnqueueTask: When a task is queued
    - StartTaskExecution: When a task starts executing
    - FinalizeTask: When a task completes

Replay:
    - Does NOT start Celery
    - Does NOT replay scheduling
    - Replays business decisions only

Usage:
    from replay_engine.adapters.celery import replay_task

    @replay_task
    def process_order(order_id: str) -> dict:
        # Your task logic here
        return {'status': 'completed'}
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from functools import wraps
from typing import Any, Callable, TypeVar

from replay_engine.core.command import Command
from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.event import Event
from replay_engine.store.repository import EventStore


R = TypeVar("R")

# Global configuration
_store: EventStore | None = None
_enabled: bool = True


def configure(store: EventStore, enabled: bool = True) -> None:
    """Configure the Celery adapter.

    Args:
        store: Event store for recording.
        enabled: Whether to capture task execution.
    """
    global _store, _enabled
    _store = store
    _enabled = enabled


# ===================
# Task Commands
# ===================


@dataclass(frozen=True, kw_only=True)
class EnqueueTask(Command):
    """Command representing task enqueue."""

    task_name: str
    task_id: str
    args: tuple[Any, ...] = field(default_factory=tuple)
    kwargs: dict[str, Any] = field(default_factory=dict)
    queue: str = "default"


@dataclass(frozen=True, kw_only=True)
class StartTaskExecution(Command):
    """Command representing task execution start."""

    task_name: str
    task_id: str
    worker_id: str = ""


@dataclass(frozen=True, kw_only=True)
class FinalizeTask(Command):
    """Command representing task completion."""

    task_name: str
    task_id: str
    status: str  # 'success', 'failure', 'retry'
    result: Any = None
    error: str | None = None
    duration_ms: float = 0.0


# ===================
# Task Events
# ===================


@dataclass(frozen=True, kw_only=True)
class TaskEnqueued(Event):
    """Event when task is queued."""

    task_name: str
    task_id: str
    queue: str


@dataclass(frozen=True, kw_only=True)
class TaskStarted(Event):
    """Event when task starts executing."""

    task_name: str
    task_id: str
    started_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True, kw_only=True)
class TaskCompleted(Event):
    """Event when task completes successfully."""

    task_name: str
    task_id: str
    duration_ms: float


@dataclass(frozen=True, kw_only=True)
class TaskFailed(Event):
    """Event when task fails."""

    task_name: str
    task_id: str
    error: str


def replay_task(func: Callable[..., R]) -> Callable[..., R]:
    """Decorator for Celery tasks to capture execution.

    Wraps a task function to record start and end as commands.
    The actual business logic is captured separately.

    Args:
        func: Celery task function.

    Returns:
        Wrapped task function.

    Example:
        from celery import shared_task
        from replay_engine.adapters.celery import replay_task

        @shared_task
        @replay_task
        def process_order(order_id: str) -> dict:
            # Business logic here
            return {'processed': True}
    """

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> R:
        if not _enabled or not _store:
            return func(*args, **kwargs)

        # Get task info from Celery context if available
        task_id = kwargs.pop("__task_id__", None) or str(id(func))
        task_name = f"{func.__module__}.{func.__name__}"

        # Record start
        start_cmd = StartTaskExecution(
            task_name=task_name,
            task_id=task_id,
            correlation_id=task_id,
        )
        env = Env.capture()
        start_event = TaskStarted(
            task_name=task_name,
            task_id=task_id,
            started_at=env.now,
        ).with_causation(start_cmd.command_id, 0)

        _store.append_command(start_cmd, env)
        _store.append_events([start_event])

        # Execute task
        start_time = datetime.now()
        try:
            with deterministic_context(env):
                result = func(*args, **kwargs)

            # Record success
            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            end_cmd = FinalizeTask(
                task_name=task_name,
                task_id=task_id,
                status="success",
                result=result,
                duration_ms=duration_ms,
                correlation_id=task_id,
            )
            end_env = Env.capture()
            end_event = TaskCompleted(
                task_name=task_name,
                task_id=task_id,
                duration_ms=duration_ms,
            ).with_causation(end_cmd.command_id, 0)

            _store.append_command(end_cmd, end_env)
            _store.append_events([end_event])

            return result

        except Exception as e:
            # Record failure
            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            end_cmd = FinalizeTask(
                task_name=task_name,
                task_id=task_id,
                status="failure",
                error=str(e),
                duration_ms=duration_ms,
                correlation_id=task_id,
            )
            end_env = Env.capture()
            end_event = TaskFailed(
                task_name=task_name,
                task_id=task_id,
                error=str(e),
            ).with_causation(end_cmd.command_id, 0)

            _store.append_command(end_cmd, end_env)
            _store.append_events([end_event])

            raise

    return wrapper


# Example usage documentation
CELERY_EXAMPLE = '''
# celeryconfig.py
from replay_engine.adapters.celery import configure
from replay_engine.store import EventStore

# Configure on worker startup
store = EventStore('/app/data/events.db')
configure(store, enabled=True)


# tasks.py
from celery import shared_task
from replay_engine.adapters.celery import replay_task

@shared_task
@replay_task
def process_order(order_id: str) -> dict:
    """Process an order.

    The task execution is captured as commands:
    1. StartTaskExecution - when task starts
    2. (Your business commands here)
    3. FinalizeTask - when task completes

    Replay will:
    - Replay the business commands
    - Validate invariants
    - NOT restart Celery or reschedule
    """
    from myapp.domain.commands import ReserveInventory
    from myapp.domain.handler import handle_command

    # Your business logic - this should also capture commands
    command = ReserveInventory(
        sku="WIDGET-001",
        quantity=1,
        order_id=order_id,
    )

    events = capture_command(command)

    return {
        'order_id': order_id,
        'events': len(events),
    }
'''
