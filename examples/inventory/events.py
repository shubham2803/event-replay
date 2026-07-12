"""Inventory and Order domain events.

These events represent facts that occurred as results
of command execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from replay_engine.core.event import Event


# ====================
# Inventory Events
# ====================


@dataclass(frozen=True, kw_only=True)
class ProductCreated(Event):
    """A new product was created.

    Attributes:
        sku: Stock keeping unit identifier.
        name: Product name.
        initial_stock: Starting quantity.
    """

    sku: str
    name: str
    initial_stock: int


@dataclass(frozen=True, kw_only=True)
class StockAdded(Event):
    """Stock was added to a product.

    Attributes:
        sku: Product identifier.
        quantity: Amount added.
        new_total: Stock level after addition.
        reason: Why stock was added.
    """

    sku: str
    quantity: int
    new_total: int
    reason: str


@dataclass(frozen=True, kw_only=True)
class InventoryReserved(Event):
    """Inventory was reserved for an order.

    Attributes:
        sku: Product identifier.
        quantity: Amount reserved.
        order_id: Order the reservation is for.
        available_after: Available stock after reservation.
    """

    sku: str
    quantity: int
    order_id: str
    available_after: int


@dataclass(frozen=True, kw_only=True)
class ReservationReleased(Event):
    """A reservation was released.

    Attributes:
        sku: Product identifier.
        quantity: Amount released.
        order_id: Order the reservation was for.
        available_after: Available stock after release.
    """

    sku: str
    quantity: int
    order_id: str
    available_after: int


@dataclass(frozen=True, kw_only=True)
class ReservationConfirmed(Event):
    """A reservation was confirmed, reducing actual stock.

    Attributes:
        sku: Product identifier.
        quantity: Amount confirmed.
        order_id: Order being confirmed.
        stock_after: Actual stock level after confirmation.
    """

    sku: str
    quantity: int
    order_id: str
    stock_after: int


@dataclass(frozen=True, kw_only=True)
class InsufficientStock(Event):
    """Attempted operation failed due to insufficient stock.

    Attributes:
        sku: Product identifier.
        requested: Amount requested.
        available: Amount actually available.
        order_id: Order that triggered the failure.
    """

    sku: str
    requested: int
    available: int
    order_id: str


# ====================
# Order Events
# ====================


@dataclass(frozen=True, kw_only=True)
class OrderCreated(Event):
    """A new order was created.

    Attributes:
        order_id: Order identifier.
        customer_id: Customer ID.
        item_count: Number of line items.
        total_amount: Order total.
    """

    order_id: str
    customer_id: str
    item_count: int
    total_amount: float


@dataclass(frozen=True, kw_only=True)
class OrderSubmitted(Event):
    """An order was submitted for processing.

    Attributes:
        order_id: Order identifier.
        submitted_at: Submission timestamp.
    """

    order_id: str
    submitted_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True, kw_only=True)
class OrderConfirmed(Event):
    """An order was confirmed.

    Attributes:
        order_id: Order identifier.
        confirmed_at: Confirmation timestamp.
    """

    order_id: str
    confirmed_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True, kw_only=True)
class OrderCancelled(Event):
    """An order was cancelled.

    Attributes:
        order_id: Order identifier.
        reason: Cancellation reason.
        cancelled_at: Cancellation timestamp.
    """

    order_id: str
    reason: str
    cancelled_at: datetime = field(default_factory=datetime.now)


@dataclass(frozen=True, kw_only=True)
class OrderFailed(Event):
    """An order processing failed.

    Attributes:
        order_id: Order identifier.
        reason: Failure reason.
        failed_items: SKUs that failed.
    """

    order_id: str
    reason: str
    failed_items: tuple[str, ...] = field(default_factory=tuple)
