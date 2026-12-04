"""Event base class and registry.

Events represent facts that occurred as a result of commands.
They are immutable, append-only, domain-specific, and the source of truth.
"""

from __future__ import annotations

import json
import uuid
from abc import ABC
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar, Self


@dataclass(frozen=True, kw_only=True)
class Event(ABC):
    """Base class for all events.

    Events are immutable facts that occurred as a result of command execution.
    They represent the "what happened" and are the source of truth for state.

    Attributes:
        event_id: Unique identifier for this event instance.
        command_id: ID of the command that caused this event.
        sequence: Order of this event within the command's event list.
        timestamp: When the event was created.
    """

    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    command_id: str = ""
    sequence: int = 0
    timestamp: datetime = field(default_factory=datetime.now)

    # Class-level type identifier for serialization
    _type: ClassVar[str]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Register subclass type for serialization."""
        super().__init_subclass__(**kwargs)
        cls._type = f"{cls.__module__}.{cls.__name__}"
        EventRegistry.register(cls)

    def to_dict(self) -> dict[str, Any]:
        """Serialize event to dictionary."""
        from dataclasses import asdict

        data = asdict(self)
        data["_type"] = self._type
        if isinstance(data.get("timestamp"), datetime):
            data["timestamp"] = data["timestamp"].isoformat()
        return data

    def to_json(self) -> str:
        """Serialize event to JSON string."""
        return json.dumps(self.to_dict(), default=str)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Deserialize event from dictionary."""
        data = data.copy()
        data.pop("_type", None)
        if "timestamp" in data and isinstance(data["timestamp"], str):
            data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        return cls(**data)

    def with_causation(self, command_id: str, sequence: int) -> Self:
        """Create a copy with causation information.

        Args:
            command_id: ID of the command that caused this event.
            sequence: Order of this event in the command's event sequence.

        Returns:
            New event instance with causation set.
        """
        from dataclasses import replace

        return replace(self, command_id=command_id, sequence=sequence)


class EventRegistry:
    """Registry for event types.

    Used for deserializing events from storage.
    Events are automatically registered when their class is defined.
    """

    _registry: ClassVar[dict[str, type[Event]]] = {}

    @classmethod
    def register(cls, event_cls: type[Event]) -> None:
        """Register an event type."""
        cls._registry[event_cls._type] = event_cls

    @classmethod
    def get(cls, type_name: str) -> type[Event] | None:
        """Get an event type by its type name."""
        return cls._registry.get(type_name)

    @classmethod
    def deserialize(cls, data: dict[str, Any]) -> Event:
        """Deserialize an event from a dictionary.

        Args:
            data: Dictionary containing event data with '_type' field.

        Returns:
            Deserialized event instance.

        Raises:
            ValueError: If event type is unknown.
        """
        type_name = data.get("_type")
        if not type_name:
            raise ValueError("Event data missing '_type' field")

        event_cls = cls.get(type_name)
        if not event_cls:
            raise ValueError(f"Unknown event type: {type_name}")

        return event_cls.from_dict(data)

    @classmethod
    def from_json(cls, json_str: str) -> Event:
        """Deserialize an event from JSON string."""
        data = json.loads(json_str)
        return cls.deserialize(data)

    @classmethod
    def list_types(cls) -> list[str]:
        """List all registered event types."""
        return list(cls._registry.keys())

    @classmethod
    def clear(cls) -> None:
        """Clear all registered types (useful for testing)."""
        cls._registry.clear()
