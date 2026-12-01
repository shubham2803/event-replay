"""Tests for inventory domain."""

from datetime import datetime

import pytest

from replay_engine.core.env import Env, deterministic_context
from replay_engine.core.state import StateProjector
from replay_engine.store.repository import EventStore

from examples.inventory.commands import (
    CreateProduct,
    ReserveInventory,
    AddStock,
)
from examples.inventory.events import (
    ProductCreated,
    InventoryReserved,
    InsufficientStock,
)
from examples.inventory.handler import handle_command, handle_reserve_inventory_fixed
from examples.inventory.invariants import (
    InventoryNeverNegative,
    AvailableStockNonNegative,
    check_all_invariants,
)
from examples.inventory.state import InventoryState


class TestInventoryCommands:
    """Test inventory command handling."""

    def test_create_product(self) -> None:
        state = InventoryState()
        env = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)
        cmd = CreateProduct(sku="TEST-001", name="Test Product", initial_stock=10)

        with deterministic_context(env):
            events = handle_command(cmd, env, state)

        assert len(events) == 1
        assert isinstance(events[0], ProductCreated)
        assert events[0].sku == "TEST-001"
        assert events[0].initial_stock == 10

    def test_reserve_inventory_success(self) -> None:
        state = InventoryState()
        projector = StateProjector(state)
        env = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)

        # Create product
        cmd1 = CreateProduct(sku="TEST-001", name="Test", initial_stock=10)
        with deterministic_context(env):
            events1 = handle_command(cmd1, env, state)
        projector.apply_many(events1)

        # Reserve inventory
        cmd2 = ReserveInventory(sku="TEST-001", quantity=3, order_id="ORD-1")
        with deterministic_context(env):
            events2 = handle_command(cmd2, env, projector.state)

        assert len(events2) == 1
        assert isinstance(events2[0], InventoryReserved)
        assert events2[0].quantity == 3

    def test_reserve_inventory_insufficient_stock(self) -> None:
        state = InventoryState()
        projector = StateProjector(state)
        env = Env(now=datetime(2025, 6, 15, 10, 0), rand_seed=1)

        # Create product with small stock
        cmd1 = CreateProduct(sku="LIMITED", name="Limited Item", initial_stock=2)
        with deterministic_context(env):
            events1 = handle_command(cmd1, env, state)
        projector.apply_many(events1)

        # Try to reserve more than available
        cmd2 = ReserveInventory(sku="LIMITED", quantity=5, order_id="ORD-1")
        with deterministic_context(env):
            events2 = handle_command(cmd2, env, projector.state)

        assert len(events2) == 1
        assert isinstance(events2[0], InsufficientStock)


class TestInventoryInvariants:
    """Test inventory invariants."""

    def test_inventory_never_negative_passes(self) -> None:
        state = InventoryState()
        projector = StateProjector(state)
        env = Env(now=datetime.now(), rand_seed=1)

        # Create product
        cmd = CreateProduct(sku="GOOD", name="Good Product", initial_stock=10)
        with deterministic_context(env):
            events = handle_command(cmd, env, state)
        projector.apply_many(events)

        inv = InventoryNeverNegative()
        result = inv.check(projector.state)

        assert result.passed

    def test_available_stock_violation_detected(self) -> None:
        """Test that the oversell bug is detected by invariants."""
        state = InventoryState()
        projector = StateProjector(state)
        env = Env(now=datetime.now(), rand_seed=1)

        # Create product with 5 units
        cmd1 = CreateProduct(sku="GADGET", name="Gadget", initial_stock=5)
        with deterministic_context(env):
            events1 = handle_command(cmd1, env, state)
        projector.apply_many(events1)

        # First reservation of 3 (available becomes 2)
        cmd2 = ReserveInventory(sku="GADGET", quantity=3, order_id="ORD-A")
        with deterministic_context(env):
            events2 = handle_command(cmd2, env, projector.state)
        projector.apply_many(events2)

        # Second reservation of 3 (bug: checks stock=5, not available=2)
        cmd3 = ReserveInventory(sku="GADGET", quantity=3, order_id="ORD-B")
        with deterministic_context(env):
            events3 = handle_command(cmd3, env, projector.state)
        projector.apply_many(events3)

        # Check invariants
        inv = AvailableStockNonNegative()
        result = inv.check(projector.state)

        # Available = 5 - 6 = -1, should fail
        assert not result.passed
        assert "GADGET" in result.message


class TestFixedHandler:
    """Test the fixed handler correctly prevents oversell."""

    def test_fixed_handler_prevents_oversell(self) -> None:
        state = InventoryState()
        projector = StateProjector(state)
        env = Env(now=datetime.now(), rand_seed=1)

        # Create product with 5 units
        cmd1 = CreateProduct(sku="FIXED", name="Fixed Product", initial_stock=5)
        with deterministic_context(env):
            events1 = handle_command(cmd1, env, state)
        projector.apply_many(events1)

        # First reservation of 3 (available becomes 2)
        cmd2 = ReserveInventory(sku="FIXED", quantity=3, order_id="ORD-A")
        with deterministic_context(env):
            events2 = handle_reserve_inventory_fixed(cmd2, env, projector.state)
        projector.apply_many(events2)

        # Second reservation of 3 - should fail with fixed handler
        cmd3 = ReserveInventory(sku="FIXED", quantity=3, order_id="ORD-B")
        with deterministic_context(env):
            events3 = handle_reserve_inventory_fixed(cmd3, env, projector.state)

        # Should get InsufficientStock, not InventoryReserved
        assert len(events3) == 1
        assert isinstance(events3[0], InsufficientStock)
        assert events3[0].available == 2
        assert events3[0].requested == 3
