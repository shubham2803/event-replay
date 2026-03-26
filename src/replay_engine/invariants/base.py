"""Invariant validation engine.

Invariants express domain correctness rules that must hold after
every state transition. Violations indicate bugs or data corruption.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar, Generic, TypeVar

from replay_engine.core.state import State

S = TypeVar("S", bound=State)


class InvariantSeverity(Enum):
    """Severity level for invariant violations."""

    WARNING = "warning"  # Log but continue
    ERROR = "error"  # Fail command but continue replay
    CRITICAL = "critical"  # Stop replay immediately


@dataclass(frozen=True)
class InvariantResult:
    """Result of checking an invariant.

    Attributes:
        passed: Whether the invariant passed.
        invariant_name: Name of the invariant.
        message: Human-readable description of result/violation.
        severity: Severity if violated.
        context: Additional context data.
    """

    passed: bool
    invariant_name: str
    message: str = ""
    severity: InvariantSeverity = InvariantSeverity.ERROR
    context: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls, name: str) -> InvariantResult:
        """Create a passing result."""
        return cls(passed=True, invariant_name=name, message="OK")

    @classmethod
    def violation(
        cls,
        name: str,
        message: str,
        severity: InvariantSeverity = InvariantSeverity.ERROR,
        **context: Any,
    ) -> InvariantResult:
        """Create a violation result."""
        return cls(
            passed=False,
            invariant_name=name,
            message=message,
            severity=severity,
            context=context,
        )


class InvariantViolation(Exception):
    """Exception raised when an invariant is violated.

    Attributes:
        result: The InvariantResult that failed.
    """

    def __init__(self, result: InvariantResult) -> None:
        self.result = result
        super().__init__(f"Invariant '{result.invariant_name}' violated: {result.message}")


class Invariant(ABC, Generic[S]):
    """Base class for domain invariants.

    Invariants check that domain rules hold after state transitions.
    They should be:
    - Pure (no side effects)
    - Fast (run after every event)
    - Specific (check one rule)

    Example:
        >>> class InventoryNeverNegative(Invariant[InventoryState]):
        ...     name = "inventory_never_negative"
        ...
        ...     def check(self, state: InventoryState) -> InvariantResult:
        ...         for sku, qty in state.stock.items():
        ...             if qty < 0:
        ...                 return InvariantResult.violation(
        ...                     self.name,
        ...                     f"Negative stock for {sku}: {qty}",
        ...                     sku=sku, quantity=qty
        ...                 )
        ...         return InvariantResult.ok(self.name)
    """

    # Unique name for this invariant
    name: ClassVar[str]

    # Whether to run on every event or only on explicit check
    run_always: ClassVar[bool] = True

    # Severity of violations
    severity: ClassVar[InvariantSeverity] = InvariantSeverity.ERROR

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Register invariant subclass."""
        super().__init_subclass__(**kwargs)
        if hasattr(cls, "name") and cls.name:
            InvariantRegistry.register(cls)

    @abstractmethod
    def check(self, state: S) -> InvariantResult:
        """Check if the invariant holds for the given state.

        Args:
            state: The current state to validate.

        Returns:
            InvariantResult indicating pass or violation.
        """
        ...

    def check_or_raise(self, state: S) -> None:
        """Check invariant and raise if violated.

        Args:
            state: The state to check.

        Raises:
            InvariantViolation: If invariant is violated.
        """
        result = self.check(state)
        if not result.passed:
            raise InvariantViolation(result)


class InvariantRegistry:
    """Registry for invariant types.

    Invariants are automatically registered when their class is defined.
    """

    _registry: ClassVar[dict[str, type[Invariant[Any]]]] = {}

    @classmethod
    def register(cls, invariant_cls: type[Invariant[Any]]) -> None:
        """Register an invariant type."""
        cls._registry[invariant_cls.name] = invariant_cls

    @classmethod
    def get(cls, name: str) -> type[Invariant[Any]] | None:
        """Get an invariant type by name."""
        return cls._registry.get(name)

    @classmethod
    def list_names(cls) -> list[str]:
        """List all registered invariant names."""
        return list(cls._registry.keys())

    @classmethod
    def create_all(cls) -> list[Invariant[Any]]:
        """Create instances of all registered invariants."""
        return [inv_cls() for inv_cls in cls._registry.values()]

    @classmethod
    def clear(cls) -> None:
        """Clear all registered invariants."""
        cls._registry.clear()


@dataclass
class InvariantChecker(Generic[S]):
    """Checks multiple invariants against state.

    Example:
        >>> checker = InvariantChecker([
        ...     InventoryNeverNegative(),
        ...     OrderItemsExist(),
        ... ])
        >>> results = checker.check_all(state)
        >>> violations = checker.get_violations(state)
    """

    invariants: list[Invariant[S]]

    def check_all(self, state: S) -> list[InvariantResult]:
        """Check all invariants and return results.

        Args:
            state: The state to check.

        Returns:
            List of results for all invariants.
        """
        return [inv.check(state) for inv in self.invariants]

    def get_violations(self, state: S) -> list[InvariantResult]:
        """Get only the violations.

        Args:
            state: The state to check.

        Returns:
            List of failed invariant results.
        """
        return [r for r in self.check_all(state) if not r.passed]

    def check_or_raise(self, state: S) -> None:
        """Check all and raise on first violation.

        Args:
            state: The state to check.

        Raises:
            InvariantViolation: On first violation found.
        """
        for inv in self.invariants:
            inv.check_or_raise(state)

    def to_checker_function(self) -> callable:
        """Convert to a simple checker function for ReplayEngine.

        Returns:
            A function that takes state and returns list of violation messages.
        """

        def checker(state: S) -> list[str]:
            violations = self.get_violations(state)
            return [f"{v.invariant_name}: {v.message}" for v in violations]

        return checker


def create_simple_invariant(
    name: str,
    check_fn: callable,
    severity: InvariantSeverity = InvariantSeverity.ERROR,
) -> Invariant[Any]:
    """Create a simple invariant from a function.

    Args:
        name: Name for the invariant.
        check_fn: Function that takes state and returns (bool, message).
        severity: Severity level.

    Returns:
        An Invariant instance.
    """

    class SimpleInvariant(Invariant[Any]):
        pass

    # Don't auto-register simple invariants
    SimpleInvariant.name = name
    SimpleInvariant.severity = severity

    def check(self: Invariant[Any], state: Any) -> InvariantResult:
        passed, message = check_fn(state)
        if passed:
            return InvariantResult.ok(name)
        return InvariantResult.violation(name, message, severity)

    SimpleInvariant.check = check

    # Remove from registry since it was auto-added
    InvariantRegistry._registry.pop(name, None)

    return SimpleInvariant()
