"""Command handlers for inventory domain.

These handlers implement the business logic for processing commands
and producing events.
"""

from __future__ import annotations

from replay_engine.core.command import Command
from replay_engine.core.env import Env, clock
from replay_engine.core.event import Event

from examples.inventory.commands import (
    AddStock,
    CancelOrder,
    ConfirmOrder,
    ConfirmReservation,
    CreateOrder,
    CreateProduct,
    ReleaseReservation,
    ReserveInventory,
    SubmitOrder,
)
from examples.inventory.events import (
    InsufficientStock,
    InventoryReserved,
    OrderCancelled,
    OrderConfirmed,
    OrderCreated,
    OrderSubmitted,
    ProductCreated,
    ReservationConfirmed,
    ReservationReleased,
    StockAdded,
)
from examples.inventory.state import InventoryState


def handle_command(
    command: Command,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle a command and return resulting events.

    This is the main entry point for command processing.

    Args:
        command: The command to handle.
        env: Deterministic environment.
        state: Current state.

    Returns:
        List of events produced by the command.
    """
    if isinstance(command, CreateProduct):
        return handle_create_product(command, env, state)
    elif isinstance(command, AddStock):
        return handle_add_stock(command, env, state)
    elif isinstance(command, ReserveInventory):
        return handle_reserve_inventory(command, env, state)
    elif isinstance(command, ReleaseReservation):
        return handle_release_reservation(command, env, state)
    elif isinstance(command, ConfirmReservation):
        return handle_confirm_reservation(command, env, state)
    elif isinstance(command, CreateOrder):
        return handle_create_order(command, env, state)
    elif isinstance(command, SubmitOrder):
        return handle_submit_order(command, env, state)
    elif isinstance(command, ConfirmOrder):
        return handle_confirm_order(command, env, state)
    elif isinstance(command, CancelOrder):
        return handle_cancel_order(command, env, state)
    else:
        raise ValueError(f"Unknown command type: {type(command)}")


def handle_create_product(
    cmd: CreateProduct,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle CreateProduct command."""
    return [
        ProductCreated(
            sku=cmd.sku,
            name=cmd.name,
            initial_stock=cmd.initial_stock,
            timestamp=env.now,
        )
    ]


def handle_add_stock(
    cmd: AddStock,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle AddStock command."""
    product = state.get_product(cmd.sku)
    if not product:
        return []  # Product doesn't exist

    new_total = product.stock + cmd.quantity
    return [
        StockAdded(
            sku=cmd.sku,
            quantity=cmd.quantity,
            new_total=new_total,
            reason=cmd.reason,
            timestamp=env.now,
        )
    ]


def handle_reserve_inventory(
    cmd: ReserveInventory,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle ReserveInventory command.

    Note: This handler has a BUG that can cause overselling.
    It doesn't properly check available stock.
    """
    product = state.get_product(cmd.sku)
    if not product:
        return [
            InsufficientStock(
                sku=cmd.sku,
                requested=cmd.quantity,
                available=0,
                order_id=cmd.order_id,
                timestamp=env.now,
            )
        ]

    # BUG: This should check product.available, not product.stock
    # Using stock allows overbooking when there are existing reservations
    if cmd.quantity > product.stock:  # BUG: should be product.available
        return [
            InsufficientStock(
                sku=cmd.sku,
                requested=cmd.quantity,
                available=product.available,
                order_id=cmd.order_id,
                timestamp=env.now,
            )
        ]

    available_after = product.available - cmd.quantity
    return [
        InventoryReserved(
            sku=cmd.sku,
            quantity=cmd.quantity,
            order_id=cmd.order_id,
            available_after=available_after,
            timestamp=env.now,
        )
    ]


def handle_reserve_inventory_fixed(
    cmd: ReserveInventory,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """FIXED version of ReserveInventory handler.

    This correctly checks available stock instead of total stock.
    """
    product = state.get_product(cmd.sku)
    if not product:
        return [
            InsufficientStock(
                sku=cmd.sku,
                requested=cmd.quantity,
                available=0,
                order_id=cmd.order_id,
                timestamp=env.now,
            )
        ]

    # FIXED: Check available (stock - reserved) instead of stock
    if cmd.quantity > product.available:
        return [
            InsufficientStock(
                sku=cmd.sku,
                requested=cmd.quantity,
                available=product.available,
                order_id=cmd.order_id,
                timestamp=env.now,
            )
        ]

    available_after = product.available - cmd.quantity
    return [
        InventoryReserved(
            sku=cmd.sku,
            quantity=cmd.quantity,
            order_id=cmd.order_id,
            available_after=available_after,
            timestamp=env.now,
        )
    ]


def handle_release_reservation(
    cmd: ReleaseReservation,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle ReleaseReservation command."""
    product = state.get_product(cmd.sku)
    if not product:
        return []

    available_after = product.available + cmd.quantity
    return [
        ReservationReleased(
            sku=cmd.sku,
            quantity=cmd.quantity,
            order_id=cmd.order_id,
            available_after=available_after,
            timestamp=env.now,
        )
    ]


def handle_confirm_reservation(
    cmd: ConfirmReservation,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle ConfirmReservation command."""
    product = state.get_product(cmd.sku)
    if not product:
        return []

    stock_after = product.stock - cmd.quantity
    return [
        ReservationConfirmed(
            sku=cmd.sku,
            quantity=cmd.quantity,
            order_id=cmd.order_id,
            stock_after=stock_after,
            timestamp=env.now,
        )
    ]


def handle_create_order(
    cmd: CreateOrder,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle CreateOrder command."""
    total = sum(item.quantity * item.unit_price for item in cmd.items)
    return [
        OrderCreated(
            order_id=cmd.order_id,
            customer_id=cmd.customer_id,
            item_count=len(cmd.items),
            total_amount=total,
            timestamp=env.now,
        )
    ]


def handle_submit_order(
    cmd: SubmitOrder,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle SubmitOrder command."""
    return [
        OrderSubmitted(
            order_id=cmd.order_id,
            submitted_at=env.now,
            timestamp=env.now,
        )
    ]


def handle_confirm_order(
    cmd: ConfirmOrder,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle ConfirmOrder command."""
    return [
        OrderConfirmed(
            order_id=cmd.order_id,
            confirmed_at=env.now,
            timestamp=env.now,
        )
    ]


def handle_cancel_order(
    cmd: CancelOrder,
    env: Env,
    state: InventoryState,
) -> list[Event]:
    """Handle CancelOrder command."""
    return [
        OrderCancelled(
            order_id=cmd.order_id,
            reason=cmd.reason,
            cancelled_at=env.now,
            timestamp=env.now,
        )
    ]
