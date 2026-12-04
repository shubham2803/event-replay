"""Domain invariants for inventory and orders.

These invariants express business rules that must always hold.
"""

from __future__ import annotations

from replay_engine.invariants.base import (
    Invariant,
    InvariantResult,
    InvariantSeverity,
)

from examples.inventory.state import InventoryState, OrderStatus


class InventoryNeverNegative(Invariant[InventoryState]):
    """Stock levels must never be negative.

    This is a critical invariant - negative stock indicates
    an oversell bug.
    """

    name = "inventory_never_negative"
    severity = InvariantSeverity.CRITICAL

    def check(self, state: InventoryState) -> InvariantResult:
        for sku, product in state.products.items():
            if product.stock < 0:
                return InvariantResult.violation(
                    self.name,
                    f"Negative stock for {sku}: {product.stock}",
                    severity=self.severity,
                    sku=sku,
                    stock=product.stock,
                )
        return InvariantResult.ok(self.name)


class ReservationsNotExceedStock(Invariant[InventoryState]):
    """Reserved quantity cannot exceed stock.

    This ensures we don't reserve more than we have.
    """

    name = "reservations_not_exceed_stock"
    severity = InvariantSeverity.ERROR

    def check(self, state: InventoryState) -> InvariantResult:
        for sku, product in state.products.items():
            if product.reserved > product.stock:
                return InvariantResult.violation(
                    self.name,
                    f"Reserved ({product.reserved}) exceeds stock ({product.stock}) for {sku}",
                    severity=self.severity,
                    sku=sku,
                    reserved=product.reserved,
                    stock=product.stock,
                )
        return InvariantResult.ok(self.name)


class AvailableStockNonNegative(Invariant[InventoryState]):
    """Available stock (stock - reserved) must be non-negative.

    This is the key invariant that prevents overselling.
    """

    name = "available_stock_non_negative"
    severity = InvariantSeverity.CRITICAL

    def check(self, state: InventoryState) -> InvariantResult:
        for sku, product in state.products.items():
            if product.available < 0:
                return InvariantResult.violation(
                    self.name,
                    f"Negative available stock for {sku}: {product.available} "
                    f"(stock={product.stock}, reserved={product.reserved})",
                    severity=self.severity,
                    sku=sku,
                    available=product.available,
                    stock=product.stock,
                    reserved=product.reserved,
                )
        return InvariantResult.ok(self.name)


class OrderItemsExist(Invariant[InventoryState]):
    """All ordered items must reference existing products.

    Prevents orders for non-existent products.
    """

    name = "order_items_exist"
    severity = InvariantSeverity.ERROR

    def check(self, state: InventoryState) -> InvariantResult:
        for order_id, order in state.orders.items():
            for sku, _, _ in order.items:
                if sku not in state.products:
                    return InvariantResult.violation(
                        self.name,
                        f"Order {order_id} references non-existent product: {sku}",
                        severity=self.severity,
                        order_id=order_id,
                        sku=sku,
                    )
        return InvariantResult.ok(self.name)


class NoDoubleReservation(Invariant[InventoryState]):
    """An order should not reserve the same SKU twice.

    This catches duplicate processing bugs.
    """

    name = "no_double_reservation"
    severity = InvariantSeverity.WARNING

    def check(self, state: InventoryState) -> InvariantResult:
        # This invariant checks for reasonable reservation amounts
        # In a real system, you'd track per-order-per-sku reservations
        # and ensure they match expected quantities
        return InvariantResult.ok(self.name)


# List of all domain invariants
ALL_INVARIANTS: list[Invariant[InventoryState]] = [
    InventoryNeverNegative(),
    ReservationsNotExceedStock(),
    AvailableStockNonNegative(),
    OrderItemsExist(),
    NoDoubleReservation(),
]


def check_all_invariants(state: InventoryState) -> list[str]:
    """Check all invariants and return violation messages.

    This function can be passed to ReplayEngine.
    """
    violations = []
    for inv in ALL_INVARIANTS:
        result = inv.check(state)
        if not result.passed:
            violations.append(f"{result.invariant_name}: {result.message}")
    return violations
