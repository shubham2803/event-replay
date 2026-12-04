"""Command base class and registry.

Commands represent intent to change business state.
They are immutable, explicit, domain-specific, and replayable.
"""

from __future__ import annotations

import json
import uuid
from abc import ABC
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, ClassVar, Self


@dataclass(frozen=True, kw_only=True)
class Command(ABC):
    """Base class for all commands.

    Commands are immutable representations of intent to change business state.
    They capture the "what" of a business operation, not the "how".

    Attributes:
        command_id: Unique identifier for this command instance.
        correlation_id: Optional ID linking related commands (e.g., same request).
        timestamp: When the command was created (for recording, not determinism).
    """

    command_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    correlation_id: str | None = None
    timestamp: datetime = field(default_factory=datetime.now)

    # Class-level type identifier for serialization
    _type: ClassVar[str]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Register subclass type for serialization."""
        super().__init_subclass__(**kwargs)
        # Use full qualified name as type identifier
        cls._type = f"{cls.__module__}.{cls.__name__}"
        CommandRegistry.register(cls)

    def to_dict(self) -> dict[str, Any]:
        """Serialize command to dictionary."""
        from dataclasses import asdict

        data = asdict(self)
        data["_type"] = self._type
        # Convert datetime to ISO format
        if isinstance(data.get("timestamp"), datetime):
            data["timestamp"] = data["timestamp"].isoformat()
        return data

    def to_json(self) -> str:
        """Serialize command to JSON string."""
        return json.dumps(self.to_dict(), default=str)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Deserialize command from dictionary."""
        # Remove type marker
        data = data.copy()
        data.pop("_type", None)
        # Convert timestamp back
        if "timestamp" in data and isinstance(data["timestamp"], str):
            data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        return cls(**data)


class CommandRegistry:
    """Registry for command types.

    Used for deserializing commands from storage.
    Commands are automatically registered when their class is defined.
    """

    _registry: ClassVar[dict[str, type[Command]]] = {}

    @classmethod
    def register(cls, command_cls: type[Command]) -> None:
        """Register a command type."""
        cls._registry[command_cls._type] = command_cls

    @classmethod
    def get(cls, type_name: str) -> type[Command] | None:
        """Get a command type by its type name."""
        return cls._registry.get(type_name)

    @classmethod
    def deserialize(cls, data: dict[str, Any]) -> Command:
        """Deserialize a command from a dictionary.

        Args:
            data: Dictionary containing command data with '_type' field.

        Returns:
            Deserialized command instance.

        Raises:
            ValueError: If command type is unknown.
        """
        type_name = data.get("_type")
        if not type_name:
            raise ValueError("Command data missing '_type' field")

        command_cls = cls.get(type_name)
        if not command_cls:
            raise ValueError(f"Unknown command type: {type_name}")

        return command_cls.from_dict(data)

    @classmethod
    def from_json(cls, json_str: str) -> Command:
        """Deserialize a command from JSON string."""
        data = json.loads(json_str)
        return cls.deserialize(data)

    @classmethod
    def list_types(cls) -> list[str]:
        """List all registered command types."""
        return list(cls._registry.keys())

    @classmethod
    def clear(cls) -> None:
        """Clear all registered types (useful for testing)."""
        cls._registry.clear()
