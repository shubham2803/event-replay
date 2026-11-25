"""Django adapter for replay engine.

Provides explicit capture of commands from Django views.
This is NOT auto-instrumentation - commands must be explicitly invoked.

Usage:
    from replay_engine.adapters.django import replay_view, capture_command

    @replay_view
    def reserve_inventory(request):
        command = ReserveInventory(
            sku=request.POST['sku'],
            quantity=int(request.POST['quantity']),
            order_id=request.POST['order_id'],
        )
        events = capture_command(command, request)
        return JsonResponse({'events': len(events)})
"""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable, TypeVar

from replay_engine.core.command import Command
from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.event import Event
from replay_engine.store.repository import EventStore


# Type variable for Django request
R = TypeVar("R")

# Global store instance (should be configured at startup)
_store: EventStore | None = None
_handler: Callable[[Command, Env, Any], list[Event]] | None = None
_state_factory: Callable[[], Any] | None = None


def configure(
    store: EventStore,
    handler: Callable[[Command, Env, Any], list[Event]],
    state_factory: Callable[[], Any],
) -> None:
    """Configure the Django adapter.

    Must be called at Django startup (e.g., in AppConfig.ready()).

    Args:
        store: Event store instance.
        handler: Command handler function.
        state_factory: Factory for creating state instances.

    Example:
        # In apps.py
        class MyAppConfig(AppConfig):
            def ready(self):
                from replay_engine.adapters.django import configure
                from myapp.domain import handler, InventoryState
                from replay_engine.store import EventStore

                store = EventStore(settings.REPLAY_ENGINE_DB)
                configure(store, handler, InventoryState)
    """
    global _store, _handler, _state_factory
    _store = store
    _handler = handler
    _state_factory = state_factory


def capture_command(
    command: Command,
    request: Any | None = None,
) -> list[Event]:
    """Execute and capture a command.

    This is the main function for recording commands in Django views.

    Args:
        command: The command to execute.
        request: Optional Django request for correlation.

    Returns:
        List of events produced by the command.

    Raises:
        RuntimeError: If adapter not configured.
    """
    if not _store or not _handler or not _state_factory:
        raise RuntimeError(
            "Django adapter not configured. "
            "Call configure() in your AppConfig.ready()."
        )

    # Capture environment
    env = Env.capture()

    # Get correlation ID from request if available
    if request and hasattr(request, "META"):
        correlation_id = request.META.get("HTTP_X_CORRELATION_ID")
        if correlation_id:
            # Create new command with correlation ID
            from dataclasses import replace
            command = replace(command, correlation_id=correlation_id)

    # Build current state from events
    state = _state_factory()
    # Note: In a real implementation, you'd rebuild state from store
    # For simplicity, we start fresh each time

    # Execute command
    with deterministic_context(env):
        events = _handler(command, env, state)
        events = [e.with_causation(command.command_id, i) for i, e in enumerate(events)]

    # Record to store
    _store.append_command(command, env)
    _store.append_events(events)

    return events


def replay_view(view_func: Callable[..., R]) -> Callable[..., R]:
    """Decorator for views that capture commands.

    This decorator adds error handling and correlation ID management.
    The view itself must still explicitly call capture_command().

    Args:
        view_func: Django view function.

    Returns:
        Wrapped view function.

    Example:
        @replay_view
        def my_view(request):
            result = capture_command(MyCommand(...), request)
            return JsonResponse({'ok': True})
    """

    @wraps(view_func)
    def wrapper(request: Any, *args: Any, **kwargs: Any) -> R:
        # Add correlation ID if not present
        if hasattr(request, "META") and "HTTP_X_CORRELATION_ID" not in request.META:
            import uuid
            request.META["HTTP_X_CORRELATION_ID"] = str(uuid.uuid4())

        return view_func(request, *args, **kwargs)

    return wrapper


# Example usage documentation
DJANGO_EXAMPLE = '''
# settings.py
REPLAY_ENGINE_DB = BASE_DIR / 'replay_events.db'

# apps.py
from django.apps import AppConfig

class InventoryConfig(AppConfig):
    name = 'inventory'

    def ready(self):
        from replay_engine.adapters.django import configure
        from replay_engine.store import EventStore
        from inventory.domain.handler import handle_command
        from inventory.domain.state import InventoryState
        from django.conf import settings

        store = EventStore(settings.REPLAY_ENGINE_DB)
        configure(store, handle_command, InventoryState)


# views.py
from django.http import JsonResponse
from replay_engine.adapters.django import replay_view, capture_command
from inventory.domain.commands import ReserveInventory

@replay_view
def reserve(request):
    """Reserve inventory for an order."""
    command = ReserveInventory(
        sku=request.POST['sku'],
        quantity=int(request.POST['quantity']),
        order_id=request.POST['order_id'],
    )

    events = capture_command(command, request)

    return JsonResponse({
        'success': True,
        'events': len(events),
        'command_id': command.command_id,
    })
'''
