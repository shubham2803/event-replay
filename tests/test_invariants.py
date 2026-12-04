"""Tests for invariant engine."""

from dataclasses import dataclass
from typing import Any

import pytest

from replay_engine.core.state import State
from replay_engine.invariants.base import (
    Invariant,
    InvariantChecker,
    InvariantRegistry,
    InvariantResult,
    InvariantSeverity,
    InvariantViolation,
)


@dataclass
class TestState(State):
    """Test state for invariant tests."""

    value: int = 0
    items: list[str] = None  # type: ignore

    def __post_init__(self) -> None:
        if self.items is None:
            self.items = []

    def apply(self, event: Any) -> None:
        pass


class ValueNotNegative(Invariant[TestState]):
    """Test invariant: value >= 0."""

    name = "value_not_negative"
    severity = InvariantSeverity.ERROR

    def check(self, state: TestState) -> InvariantResult:
        if state.value < 0:
            return InvariantResult.violation(
                self.name,
                f"Value is negative: {state.value}",
                value=state.value,
            )
        return InvariantResult.ok(self.name)


class ItemsNotEmpty(Invariant[TestState]):
    """Test invariant: items not empty."""

    name = "items_not_empty"
    severity = InvariantSeverity.WARNING

    def check(self, state: TestState) -> InvariantResult:
        if len(state.items) == 0:
            return InvariantResult.violation(
                self.name,
                "Items list is empty",
                severity=self.severity,
            )
        return InvariantResult.ok(self.name)


class TestInvariantResult:
    """Test InvariantResult."""

    def test_ok_result(self) -> None:
        result = InvariantResult.ok("test_inv")

        assert result.passed
        assert result.invariant_name == "test_inv"

    def test_violation_result(self) -> None:
        result = InvariantResult.violation(
            "test_inv",
            "Something went wrong",
            key="value",
        )

        assert not result.passed
        assert result.message == "Something went wrong"
        assert result.context["key"] == "value"


class TestInvariant:
    """Test Invariant class."""

    def test_invariant_passes(self) -> None:
        inv = ValueNotNegative()
        state = TestState(value=10)

        result = inv.check(state)

        assert result.passed

    def test_invariant_fails(self) -> None:
        inv = ValueNotNegative()
        state = TestState(value=-5)

        result = inv.check(state)

        assert not result.passed
        assert "-5" in result.message

    def test_check_or_raise(self) -> None:
        inv = ValueNotNegative()
        state = TestState(value=-1)

        with pytest.raises(InvariantViolation) as exc_info:
            inv.check_or_raise(state)

        assert exc_info.value.result.invariant_name == "value_not_negative"


class TestInvariantRegistry:
    """Test InvariantRegistry."""

    def test_invariants_auto_registered(self) -> None:
        # ValueNotNegative and ItemsNotEmpty should be registered
        names = InvariantRegistry.list_names()

        assert "value_not_negative" in names
        assert "items_not_empty" in names

    def test_get_invariant(self) -> None:
        inv_cls = InvariantRegistry.get("value_not_negative")

        assert inv_cls is not None
        assert inv_cls.name == "value_not_negative"


class TestInvariantChecker:
    """Test InvariantChecker."""

    def setup_method(self) -> None:
        self.checker = InvariantChecker(
            invariants=[ValueNotNegative(), ItemsNotEmpty()]
        )

    def test_check_all_pass(self) -> None:
        state = TestState(value=10, items=["a", "b"])

        results = self.checker.check_all(state)

        assert len(results) == 2
        assert all(r.passed for r in results)

    def test_check_all_with_violations(self) -> None:
        state = TestState(value=-1, items=[])

        results = self.checker.check_all(state)
        violations = [r for r in results if not r.passed]

        assert len(violations) == 2

    def test_get_violations(self) -> None:
        state = TestState(value=-1, items=["ok"])

        violations = self.checker.get_violations(state)

        assert len(violations) == 1
        assert violations[0].invariant_name == "value_not_negative"

    def test_check_or_raise_first_violation(self) -> None:
        state = TestState(value=-1, items=[])

        with pytest.raises(InvariantViolation):
            self.checker.check_or_raise(state)
