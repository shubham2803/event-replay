"""Read-only API server for inspecting replay data.

Provides JSON endpoints for commands, events, and replay results.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from replay_engine.replay.engine import ReplayEngine
from replay_engine.store.repository import EventStore

# Global store reference (set by create_app)
_store: EventStore | None = None


def create_app(db_path: str) -> FastAPI:
    """Create the FastAPI application.

    Args:
        db_path: Path to SQLite database.

    Returns:
        FastAPI application instance.
    """
    global _store
    _store = EventStore(db_path)

    app = FastAPI(
        title="Replay Engine API",
        description="Read-only API for inspecting recorded commands and events",
        version="1.0.0",
    )

    @app.get("/")
    async def root() -> dict[str, str]:
        """API root - returns basic info."""
        return {
            "name": "Replay Engine API",
            "version": "1.0.0",
            "docs": "/docs",
        }

    @app.get("/health")
    async def health() -> dict[str, str]:
        """Health check endpoint."""
        return {"status": "healthy"}

    @app.get("/stats")
    async def stats() -> dict[str, Any]:
        """Get store statistics."""
        if not _store:
            raise HTTPException(status_code=500, detail="Store not initialized")
        return _store.get_stats()

    @app.get("/commands")
    async def list_commands(
        correlation_id: str | None = Query(None, description="Filter by correlation ID"),
        limit: int = Query(100, le=1000),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        """List recorded commands."""
        if not _store:
            raise HTTPException(status_code=500, detail="Store not initialized")

        if correlation_id:
            commands = _store.get_commands_by_correlation(correlation_id)
        else:
            commands = _store.get_all_commands()

        # Apply pagination
        total = len(commands)
        commands = commands[offset : offset + limit]

        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "commands": [
                {
                    "id": cmd.id,
                    "type": cmd.type,
                    "correlation_id": cmd.correlation_id,
                    "timestamp": cmd.timestamp.isoformat(),
                    "payload": cmd.payload,
                }
                for cmd in commands
            ],
        }

    @app.get("/commands/{command_id}")
    async def get_command(command_id: str) -> dict[str, Any]:
        """Get a specific command by ID."""
        if not _store:
            raise HTTPException(status_code=500, detail="Store not initialized")

        cmd = _store.get_command(command_id)
        if not cmd:
            raise HTTPException(status_code=404, detail="Command not found")

        events = _store.get_events_for_command(command_id)

        return {
            "id": cmd.id,
            "type": cmd.type,
            "correlation_id": cmd.correlation_id,
            "timestamp": cmd.timestamp.isoformat(),
            "payload": cmd.payload,
            "env": cmd.env.to_dict(),
            "events": [
                {
                    "id": e.id,
                    "type": e.type,
                    "sequence": e.sequence,
                    "timestamp": e.timestamp.isoformat(),
                    "payload": e.payload,
                }
                for e in events
            ],
        }

    @app.get("/events")
    async def list_events(
        command_id: str | None = Query(None, description="Filter by command ID"),
        limit: int = Query(100, le=1000),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        """List recorded events."""
        if not _store:
            raise HTTPException(status_code=500, detail="Store not initialized")

        if command_id:
            events = _store.get_events_for_command(command_id)
        else:
            events = _store.get_all_events()

        total = len(events)
        events = events[offset : offset + limit]

        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "events": [
                {
                    "id": e.id,
                    "type": e.type,
                    "command_id": e.command_id,
                    "sequence": e.sequence,
                    "timestamp": e.timestamp.isoformat(),
                    "payload": e.payload,
                }
                for e in events
            ],
        }

    @app.get("/replay")
    async def trigger_replay(
        correlation_id: str | None = Query(None),
        until_failure: bool = Query(False),
    ) -> dict[str, Any]:
        """Trigger a replay and return results.

        Note: This requires domain modules to be loaded.
        """
        if not _store:
            raise HTTPException(status_code=500, detail="Store not initialized")

        try:
            from examples.inventory.handler import handle_command
            from examples.inventory.invariants import check_all_invariants
            from examples.inventory.state import InventoryState
        except ImportError:
            raise HTTPException(
                status_code=501,
                detail="Domain modules not available for replay",
            )

        engine = ReplayEngine(
            store=_store,
            handler=handle_command,
            state_factory=InventoryState,
            invariant_checker=check_all_invariants,
        )

        if correlation_id:
            result = engine.replay_by_correlation(correlation_id)
        elif until_failure:
            result = engine.replay_until_failure()
        else:
            result = engine.replay_all()

        response = {
            "status": result.status.value,
            "commands_replayed": result.commands_replayed,
            "commands_succeeded": result.commands_succeeded,
            "commands_failed": result.commands_failed,
            "duration_ms": result.duration_ms,
        }

        if result.first_failure:
            response["first_failure"] = {
                "command_id": result.first_failure.command_id,
                "command_type": result.first_failure.command_type,
                "status": result.first_failure.status.value,
                "invariant_violations": result.first_failure.invariant_violations,
                "divergence": result.first_failure.divergence,
            }

        return response

    @app.on_event("shutdown")
    async def shutdown() -> None:
        """Close store on shutdown."""
        if _store:
            _store.close()

    return app
