"""Inventory and Order domain commands.

These commands represent intent to change business state
for inventory and order management.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from replay_engine.core.command import Command


# ====================
# Inventory Commands
# ====================


@dataclass(frozen=True, kw_only=True)
class CreateProduct(Command):
    """Create a new product in inventory.

    Attributes:
        sku: Stock keeping unit identifier.
        name: Human-readable product name.
        initial_stock: Starting inventory quantity.
    """

    sku: str
    name: str
    initial_stock: int = 0


@dataclass(frozen=True, kw_only=True)
class AddStock(Command):
    """Add stock to an existing product.

    Attributes:
        sku: Product identifier.
        quantity: Amount to add.
        reason: Why stock is being added (e.g., "restock", "return").
    """

    sku: str
    quantity: int
    reason: str = "restock"


@dataclass(frozen=True, kw_only=True)
class ReserveInventory(Command):
    """Reserve inventory for an order.

    Creates a hold on stock that prevents over-selling.

    Attributes:
        sku: Product identifier.
        quantity: Amount to reserve.
        order_id: Order this reservation is for.
    """

    sku: str
    quantity: int
    order_id: str


@dataclass(frozen=True, kw_only=True)
class ReleaseReservation(Command):
    """Release a previously made reservation.

    Used when an order is cancelled.

    Attributes:
        sku: Product identifier.
        quantity: Amount to release.
        order_id: Order the reservation was for.
    """

    sku: str
    quantity: int
    order_id: str


@dataclass(frozen=True, kw_only=True)
class ConfirmReservation(Command):
    """Confirm a reservation, converting it to actual stock reduction.

    Used when an order is confirmed/shipped.

    Attributes:
        sku: Product identifier.
        quantity: Amount to confirm.
        order_id: Order being confirmed.
    """

    sku: str
    quantity: int
    order_id: str


# ====================
# Order Commands
# ====================


@dataclass(frozen=True, kw_only=True)
class OrderItem:
    """An item in an order."""

    sku: str
    quantity: int
    unit_price: float


@dataclass(frozen=True, kw_only=True)
class CreateOrder(Command):
    """Create a new order.

    Attributes:
        order_id: Unique order identifier.
        customer_id: Customer placing the order.
        items: List of order items.
    """

    order_id: str
    customer_id: str
    items: tuple[OrderItem, ...] = field(default_factory=tuple)


@dataclass(frozen=True, kw_only=True)
class SubmitOrder(Command):
    """Submit an order for processing.

    This triggers inventory reservation.

    Attributes:
        order_id: Order to submit.
    """

    order_id: str


@dataclass(frozen=True, kw_only=True)
class ConfirmOrder(Command):
    """Confirm an order, finalizing the sale.

    Converts reservations to actual stock deductions.

    Attributes:
        order_id: Order to confirm.
    """

    order_id: str


@dataclass(frozen=True, kw_only=True)
class CancelOrder(Command):
    """Cancel an order.

    Releases any reservations.

    Attributes:
        order_id: Order to cancel.
        reason: Cancellation reason.
    """

    order_id: str
    reason: str = ""
