"""Inventory and Order domain state.

State is a materialized projection derived from events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from replay_engine.core.event import Event
from replay_engine.core.state import State

from examples.inventory.events import (
    InsufficientStock,
    InventoryReserved,
    OrderCancelled,
    OrderConfirmed,
    OrderCreated,
    OrderFailed,
    OrderSubmitted,
    ProductCreated,
    ReservationConfirmed,
    ReservationReleased,
    StockAdded,
)


class OrderStatus(Enum):
    """Status of an order."""

    DRAFT = "draft"
    SUBMITTED = "submitted"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class ProductState:
    """State of a single product.

    Attributes:
        sku: Product identifier.
        name: Product name.
        stock: Actual stock level.
        reserved: Amount currently reserved.
    """

    sku: str
    name: str
    stock: int = 0
    reserved: int = 0

    @property
    def available(self) -> int:
        """Available stock (stock - reserved)."""
        return self.stock - self.reserved


@dataclass
class OrderState:
    """State of a single order.

    Attributes:
        order_id: Order identifier.
        customer_id: Customer ID.
        status: Current order status.
        items: Order items as (sku, qty, price) tuples.
        total: Order total amount.
    """

    order_id: str
    customer_id: str
    status: OrderStatus = OrderStatus.DRAFT
    items: list[tuple[str, int, float]] = field(default_factory=list)
    total: float = 0.0


@dataclass
class InventoryState(State):
    """Aggregate state for inventory and orders.

    This is the main state class that applies all events.
    """

    products: dict[str, ProductState] = field(default_factory=dict)
    orders: dict[str, OrderState] = field(default_factory=dict)
    reservations: dict[str, dict[str, int]] = field(default_factory=dict)  # order_id -> {sku: qty}

    def apply(self, event: Event) -> None:
        """Apply an event to mutate state."""
        # Product events
        if isinstance(event, ProductCreated):
            self.products[event.sku] = ProductState(
                sku=event.sku,
                name=event.name,
                stock=event.initial_stock,
            )

        elif isinstance(event, StockAdded):
            if event.sku in self.products:
                self.products[event.sku].stock = event.new_total

        elif isinstance(event, InventoryReserved):
            if event.sku in self.products:
                self.products[event.sku].reserved += event.quantity
            # Track reservation by order
            if event.order_id not in self.reservations:
                self.reservations[event.order_id] = {}
            self.reservations[event.order_id][event.sku] = (
                self.reservations[event.order_id].get(event.sku, 0) + event.quantity
            )

        elif isinstance(event, ReservationReleased):
            if event.sku in self.products:
                self.products[event.sku].reserved -= event.quantity
            if event.order_id in self.reservations:
                if event.sku in self.reservations[event.order_id]:
                    self.reservations[event.order_id][event.sku] -= event.quantity

        elif isinstance(event, ReservationConfirmed):
            if event.sku in self.products:
                product = self.products[event.sku]
                product.stock = event.stock_after
                product.reserved -= event.quantity

        # Order events
        elif isinstance(event, OrderCreated):
            self.orders[event.order_id] = OrderState(
                order_id=event.order_id,
                customer_id=event.customer_id,
                total=event.total_amount,
            )

        elif isinstance(event, OrderSubmitted):
            if event.order_id in self.orders:
                self.orders[event.order_id].status = OrderStatus.SUBMITTED

        elif isinstance(event, OrderConfirmed):
            if event.order_id in self.orders:
                self.orders[event.order_id].status = OrderStatus.CONFIRMED

        elif isinstance(event, OrderCancelled):
            if event.order_id in self.orders:
                self.orders[event.order_id].status = OrderStatus.CANCELLED

        elif isinstance(event, OrderFailed):
            if event.order_id in self.orders:
                self.orders[event.order_id].status = OrderStatus.FAILED

    def get_product(self, sku: str) -> ProductState | None:
        """Get a product by SKU."""
        return self.products.get(sku)

    def get_order(self, order_id: str) -> OrderState | None:
        """Get an order by ID."""
        return self.orders.get(order_id)

    def to_dict(self) -> dict[str, Any]:
        """Serialize state to dictionary for debugging."""
        return {
            "products": {
                sku: {
                    "name": p.name,
                    "stock": p.stock,
                    "reserved": p.reserved,
                    "available": p.available,
                }
                for sku, p in self.products.items()
            },
            "orders": {
                oid: {
                    "customer_id": o.customer_id,
                    "status": o.status.value,
                    "total": o.total,
                }
                for oid, o in self.orders.items()
            },
        }
