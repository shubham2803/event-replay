"""Happy path scenario - everything works correctly.

This scenario demonstrates normal order processing without any bugs.
"""

from __future__ import annotations

from datetime import datetime

from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.state import StateProjector
from replay_engine.store.repository import EventStore

from examples.inventory.commands import (
    ConfirmOrder,
    ConfirmReservation,
    CreateOrder,
    CreateProduct,
    OrderItem,
    ReserveInventory,
    SubmitOrder,
)
from examples.inventory.handler import handle_command
from examples.inventory.invariants import check_all_invariants
from examples.inventory.state import InventoryState


def run_happy_path(db_path: str = ":memory:") -> EventStore:
    """Run the happy path scenario.

    Creates a product, creates an order, reserves inventory,
    and confirms the order. All invariants should pass.

    Args:
        db_path: Path to SQLite database.

    Returns:
        The event store with recorded commands and events.
    """
    store = EventStore(db_path)
    state = InventoryState()
    projector = StateProjector(state)

    # Scenario: Customer orders 3 units of a product with 10 in stock

    # Command 1: Create product with 10 units
    env1 = Env(now=datetime(2025, 6, 15, 10, 0, 0), rand_seed=100)
    cmd1 = CreateProduct(
        sku="WIDGET-001",
        name="Blue Widget",
        initial_stock=10,
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env1):
        events1 = handle_command(cmd1, env1, projector.state)
        events1 = [e.with_causation(cmd1.command_id, i) for i, e in enumerate(events1)]

    store.append_command(cmd1, env1)
    store.append_events(events1)
    projector.apply_many(events1)

    print(f"✓ Created product WIDGET-001 with stock=10")

    # Command 2: Create an order
    env2 = Env(now=datetime(2025, 6, 15, 10, 5, 0), rand_seed=101)
    cmd2 = CreateOrder(
        order_id="ORD-001",
        customer_id="CUST-123",
        items=(OrderItem(sku="WIDGET-001", quantity=3, unit_price=29.99),),
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env2):
        events2 = handle_command(cmd2, env2, projector.state)
        events2 = [e.with_causation(cmd2.command_id, i) for i, e in enumerate(events2)]

    store.append_command(cmd2, env2)
    store.append_events(events2)
    projector.apply_many(events2)

    print(f"✓ Created order ORD-001 for 3 units")

    # Command 3: Reserve inventory
    env3 = Env(now=datetime(2025, 6, 15, 10, 5, 30), rand_seed=102)
    cmd3 = ReserveInventory(
        sku="WIDGET-001",
        quantity=3,
        order_id="ORD-001",
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env3):
        events3 = handle_command(cmd3, env3, projector.state)
        events3 = [e.with_causation(cmd3.command_id, i) for i, e in enumerate(events3)]

    store.append_command(cmd3, env3)
    store.append_events(events3)
    projector.apply_many(events3)

    print(f"✓ Reserved 3 units for ORD-001 (available: {projector.state.products['WIDGET-001'].available})")

    # Command 4: Submit order
    env4 = Env(now=datetime(2025, 6, 15, 10, 6, 0), rand_seed=103)
    cmd4 = SubmitOrder(
        order_id="ORD-001",
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env4):
        events4 = handle_command(cmd4, env4, projector.state)
        events4 = [e.with_causation(cmd4.command_id, i) for i, e in enumerate(events4)]

    store.append_command(cmd4, env4)
    store.append_events(events4)
    projector.apply_many(events4)

    print(f"✓ Submitted order ORD-001")

    # Command 5: Confirm reservation (convert to actual stock deduction)
    env5 = Env(now=datetime(2025, 6, 15, 10, 10, 0), rand_seed=104)
    cmd5 = ConfirmReservation(
        sku="WIDGET-001",
        quantity=3,
        order_id="ORD-001",
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env5):
        events5 = handle_command(cmd5, env5, projector.state)
        events5 = [e.with_causation(cmd5.command_id, i) for i, e in enumerate(events5)]

    store.append_command(cmd5, env5)
    store.append_events(events5)
    projector.apply_many(events5)

    print(f"✓ Confirmed reservation (stock: {projector.state.products['WIDGET-001'].stock})")

    # Command 6: Confirm order
    env6 = Env(now=datetime(2025, 6, 15, 10, 10, 30), rand_seed=105)
    cmd6 = ConfirmOrder(
        order_id="ORD-001",
        correlation_id="ORDER-FLOW-001",
    )

    with deterministic_context(env6):
        events6 = handle_command(cmd6, env6, projector.state)
        events6 = [e.with_causation(cmd6.command_id, i) for i, e in enumerate(events6)]

    store.append_command(cmd6, env6)
    store.append_events(events6)
    projector.apply_many(events6)

    print(f"✓ Confirmed order ORD-001")

    # Check invariants
    violations = check_all_invariants(projector.state)
    if violations:
        print(f"\n✗ Invariant violations: {violations}")
    else:
        print(f"\n✓ All invariants passed!")

    # Print final state
    print(f"\nFinal state:")
    print(f"  Product WIDGET-001: stock={projector.state.products['WIDGET-001'].stock}, "
          f"reserved={projector.state.products['WIDGET-001'].reserved}")
    print(f"  Order ORD-001: status={projector.state.orders['ORD-001'].status.value}")

    return store


if __name__ == "__main__":
    run_happy_path()
