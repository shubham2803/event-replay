"""Oversell bug scenario - demonstrates the replay engine detecting a bug.

This scenario simulates a race condition where two orders try to reserve
the same inventory, causing an oversell due to a bug in the handler.

The bug: The handler checks `product.stock` instead of `product.available`
when validating reservations, allowing overbooking.
"""

from __future__ import annotations

from datetime import datetime

from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.state import StateProjector
from replay_engine.replay.engine import ReplayEngine
from replay_engine.store.repository import EventStore

from examples.inventory.commands import (
    CreateProduct,
    ReserveInventory,
)
from examples.inventory.handler import handle_command
from examples.inventory.invariants import check_all_invariants
from examples.inventory.state import InventoryState


def run_oversell_bug(db_path: str = ":memory:") -> tuple[EventStore, InventoryState]:
    """Run the oversell bug scenario.

    Creates a product with 5 units, then two orders each try to reserve 3.
    Due to a bug, both succeed, causing negative available stock.

    Args:
        db_path: Path to SQLite database.

    Returns:
        Tuple of (event store, final state).
    """
    store = EventStore(db_path)
    state = InventoryState()
    projector = StateProjector(state)

    print("=" * 60)
    print("OVERSELL BUG SCENARIO")
    print("=" * 60)
    print("\nThis scenario demonstrates a bug where the inventory")
    print("reservation check uses total stock instead of available stock,")
    print("allowing multiple orders to reserve more than available.\n")

    # Command 1: Create product with only 5 units
    env1 = Env(now=datetime(2025, 6, 15, 14, 0, 0), rand_seed=200)
    cmd1 = CreateProduct(
        sku="GADGET-X",
        name="Limited Edition Gadget",
        initial_stock=5,
        correlation_id="OVERSELL-DEMO",
    )

    with deterministic_context(env1):
        events1 = handle_command(cmd1, env1, projector.state)
        events1 = [e.with_causation(cmd1.command_id, i) for i, e in enumerate(events1)]

    store.append_command(cmd1, env1)
    store.append_events(events1)
    projector.apply_many(events1)

    print(f"[1] Created product GADGET-X with stock=5")
    print(f"    State: stock={projector.state.products['GADGET-X'].stock}, "
          f"reserved={projector.state.products['GADGET-X'].reserved}, "
          f"available={projector.state.products['GADGET-X'].available}")

    # Command 2: First order reserves 3 units
    env2 = Env(now=datetime(2025, 6, 15, 14, 0, 1), rand_seed=201)
    cmd2 = ReserveInventory(
        sku="GADGET-X",
        quantity=3,
        order_id="ORD-A",
        correlation_id="OVERSELL-DEMO",
    )

    with deterministic_context(env2):
        events2 = handle_command(cmd2, env2, projector.state)
        events2 = [e.with_causation(cmd2.command_id, i) for i, e in enumerate(events2)]

    store.append_command(cmd2, env2)
    store.append_events(events2)
    projector.apply_many(events2)

    print(f"\n[2] Order ORD-A reserves 3 units")
    print(f"    State: stock={projector.state.products['GADGET-X'].stock}, "
          f"reserved={projector.state.products['GADGET-X'].reserved}, "
          f"available={projector.state.products['GADGET-X'].available}")

    # Command 3: Second order ALSO reserves 3 units - this should fail!
    # But due to the bug, it succeeds because we check stock (5) not available (2)
    env3 = Env(now=datetime(2025, 6, 15, 14, 0, 2), rand_seed=202)
    cmd3 = ReserveInventory(
        sku="GADGET-X",
        quantity=3,
        order_id="ORD-B",
        correlation_id="OVERSELL-DEMO",
    )

    with deterministic_context(env3):
        events3 = handle_command(cmd3, env3, projector.state)
        events3 = [e.with_causation(cmd3.command_id, i) for i, e in enumerate(events3)]

    store.append_command(cmd3, env3)
    store.append_events(events3)
    projector.apply_many(events3)

    print(f"\n[3] Order ORD-B reserves 3 units (BUG: this should have failed!)")
    print(f"    State: stock={projector.state.products['GADGET-X'].stock}, "
          f"reserved={projector.state.products['GADGET-X'].reserved}, "
          f"available={projector.state.products['GADGET-X'].available}")

    # Check invariants - this should detect the oversell
    print("\n" + "-" * 60)
    print("INVARIANT CHECK")
    print("-" * 60)

    violations = check_all_invariants(projector.state)
    if violations:
        print(f"\n✗ INVARIANT VIOLATIONS DETECTED:")
        for v in violations:
            print(f"  - {v}")
    else:
        print(f"\n✓ All invariants passed (unexpected!)")

    return store, projector.state


def replay_and_detect(db_path: str) -> None:
    """Replay the scenario and detect the failing command.

    Args:
        db_path: Path to the SQLite database with recorded commands.
    """
    print("\n" + "=" * 60)
    print("REPLAY ANALYSIS")
    print("=" * 60)

    store = EventStore(db_path)

    engine = ReplayEngine(
        store=store,
        handler=handle_command,
        state_factory=InventoryState,
        invariant_checker=check_all_invariants,
    )

    result = engine.replay_until_failure()

    print(f"\nReplay completed:")
    print(f"  Status: {result.status.value}")
    print(f"  Commands replayed: {result.commands_replayed}")
    print(f"  Succeeded: {result.commands_succeeded}")
    print(f"  Failed: {result.commands_failed}")

    if result.first_failure:
        print(f"\n✗ FIRST FAILURE:")
        print(f"  Command ID: {result.first_failure.command_id}")
        print(f"  Command Type: {result.first_failure.command_type}")
        print(f"  Invariant Violations:")
        for v in result.first_failure.invariant_violations:
            print(f"    - {v}")


def main() -> None:
    """Run the full oversell bug demonstration."""
    import tempfile
    import os

    # Create temp database
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        # Run the bug scenario
        store, state = run_oversell_bug(db_path)
        store.close()

        # Replay and analyze
        replay_and_detect(db_path)

        print("\n" + "=" * 60)
        print("CONCLUSION")
        print("=" * 60)
        print("""
The replay engine detected that Command 3 (ReserveInventory for ORD-B)
caused an invariant violation: available stock became negative.

THE BUG: In handler.py, handle_reserve_inventory() checks:
    if cmd.quantity > product.stock:  # BUG!

It should check:
    if cmd.quantity > product.available:  # FIXED

The fix is in handle_reserve_inventory_fixed() in the same file.
""")
    finally:
        os.unlink(db_path)


if __name__ == "__main__":
    main()
