"""CLI entry point for the replay engine.

Provides commands for running scenarios, replaying events,
and inspecting recorded data.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.table import Table

from replay_engine.replay.engine import ReplayEngine, ReplayStatus
from replay_engine.store.repository import EventStore

console = Console()


@click.group()
@click.version_option(version="1.0.0", prog_name="replay-engine")
def main() -> None:
    """Deterministic Replay & Debugging Engine.

    A CLI tool for deterministic replay of business-level decisions.
    """
    pass


@main.command()
@click.argument("scenario_path", type=click.Path(exists=True))
@click.option("--db", default="./events.db", help="Path to SQLite database")
def run(scenario_path: str, db: str) -> None:
    """Run a scenario file.

    SCENARIO_PATH is the path to a Python file containing the scenario to run.
    The file should have a main() or run_*() function.
    """
    path = Path(scenario_path)
    console.print(f"[bold blue]Running scenario:[/] {path.name}")

    # Load and execute the scenario module
    spec = importlib.util.spec_from_file_location("scenario", path)
    if spec and spec.loader:
        module = importlib.util.module_from_spec(spec)
        sys.modules["scenario"] = module
        spec.loader.exec_module(module)

        # Look for main() or run_* function
        if hasattr(module, "main"):
            module.main()
        else:
            # Find first run_* function
            for name in dir(module):
                if name.startswith("run_") and callable(getattr(module, name)):
                    func = getattr(module, name)
                    func(db)
                    break
            else:
                console.print("[red]No main() or run_*() function found in scenario[/]")
                sys.exit(1)


@main.command()
@click.option("--db", required=True, help="Path to SQLite database")
@click.option("--correlation", "-c", help="Filter by correlation ID")
@click.option("--until-failure", is_flag=True, help="Stop at first failure")
def replay(db: str, correlation: Optional[str], until_failure: bool) -> None:
    """Replay recorded commands.

    Replays commands from the event store and validates invariants.
    """
    if not Path(db).exists():
        console.print(f"[red]Database not found:[/] {db}")
        sys.exit(1)

    store = EventStore(db)

    # Import domain modules to register command/event types
    try:
        import examples.inventory.commands  # noqa
        import examples.inventory.events  # noqa
        from examples.inventory.handler import handle_command
        from examples.inventory.invariants import check_all_invariants
        from examples.inventory.state import InventoryState
    except ImportError:
        console.print("[yellow]Warning: Could not load inventory domain[/]")
        console.print("Using generic handler (limited functionality)")
        handle_command = lambda cmd, env, state: []  # type: ignore
        check_all_invariants = lambda state: []  # type: ignore
        from replay_engine.core.state import State as InventoryState  # type: ignore

    engine = ReplayEngine(
        store=store,
        handler=handle_command,
        state_factory=InventoryState,
        invariant_checker=check_all_invariants,
    )

    console.print(f"\n[bold blue]Replaying commands from:[/] {db}")

    if correlation:
        console.print(f"[dim]Filtering by correlation ID: {correlation}[/]")
        result = engine.replay_by_correlation(correlation)
    elif until_failure:
        console.print("[dim]Stopping at first failure[/]")
        result = engine.replay_until_failure()
    else:
        result = engine.replay_all()

    # Display results
    console.print()

    status_color = "green" if result.success else "red"
    console.print(f"[bold {status_color}]Status:[/] {result.status.value}")
    console.print(f"Commands replayed: {result.commands_replayed}")
    console.print(f"Succeeded: [green]{result.commands_succeeded}[/]")
    console.print(f"Failed: [red]{result.commands_failed}[/]")
    console.print(f"Duration: {result.duration_ms:.2f}ms")

    if result.first_failure:
        console.print(f"\n[bold red]First Failure:[/]")
        console.print(f"  Command ID: {result.first_failure.command_id}")
        console.print(f"  Type: {result.first_failure.command_type}")

        if result.first_failure.invariant_violations:
            console.print("  [red]Invariant Violations:[/]")
            for v in result.first_failure.invariant_violations:
                console.print(f"    • {v}")

        if result.first_failure.divergence:
            console.print("  [yellow]Event Divergence:[/]")
            for d in result.first_failure.divergence:
                console.print(f"    • {d}")

    store.close()

    # Exit with error code if replay failed
    if not result.success:
        sys.exit(1)


@main.command()
@click.option("--db", required=True, help="Path to SQLite database")
@click.option("--command", "-c", help="Show details for specific command ID")
@click.option("--limit", default=20, help="Maximum rows to display")
def inspect(db: str, command: Optional[str], limit: int) -> None:
    """Inspect recorded commands and events.

    Shows what's stored in the event database.
    """
    if not Path(db).exists():
        console.print(f"[red]Database not found:[/] {db}")
        sys.exit(1)

    store = EventStore(db)
    stats = store.get_stats()

    console.print(f"\n[bold blue]Event Store:[/] {db}")
    console.print(f"Total commands: {stats['command_count']}")
    console.print(f"Total events: {stats['event_count']}")

    if command:
        # Show specific command details
        stored = store.get_command(command)
        if not stored:
            console.print(f"[red]Command not found:[/] {command}")
            store.close()
            sys.exit(1)

        console.print(f"\n[bold]Command Details[/]")
        console.print(f"  ID: {stored.id}")
        console.print(f"  Type: {stored.type}")
        console.print(f"  Timestamp: {stored.timestamp}")
        console.print(f"  Correlation ID: {stored.correlation_id or 'N/A'}")
        console.print(f"\n  Payload:")
        for key, value in stored.payload.items():
            if key not in ["command_id", "timestamp", "correlation_id", "_type"]:
                console.print(f"    {key}: {value}")

        # Show events for this command
        events = store.get_events_for_command(command)
        if events:
            console.print(f"\n[bold]Events ({len(events)})[/]")
            for e in events:
                console.print(f"\n  [{e.sequence}] {e.type}")
                for key, value in e.payload.items():
                    if key not in ["event_id", "timestamp", "command_id", "sequence", "_type"]:
                        console.print(f"      {key}: {value}")
    else:
        # List all commands
        commands = store.get_all_commands()[:limit]

        if not commands:
            console.print("\n[dim]No commands recorded[/]")
        else:
            table = Table(title=f"Commands (showing {len(commands)})")
            table.add_column("ID", style="dim", max_width=12)
            table.add_column("Type", style="cyan")
            table.add_column("Correlation", style="dim")
            table.add_column("Timestamp")

            for cmd in commands:
                type_short = cmd.type.split(".")[-1]
                corr = cmd.correlation_id[:12] + "..." if cmd.correlation_id and len(cmd.correlation_id) > 15 else cmd.correlation_id or ""
                table.add_row(
                    cmd.id[:12] + "...",
                    type_short,
                    corr,
                    str(cmd.timestamp),
                )

            console.print(table)

    store.close()


@main.command()
@click.option("--db", required=True, help="Path to SQLite database")
@click.option("--port", default=8080, help="Port to serve on")
@click.option("--host", default="0.0.0.0", help="Host to bind to")
def serve(db: str, port: int, host: str) -> None:
    """Start read-only API server.

    Provides JSON endpoints for inspecting recorded commands and events.
    """
    if not Path(db).exists():
        console.print(f"[red]Database not found:[/] {db}")
        sys.exit(1)

    console.print(f"[bold blue]Starting API server[/]")
    console.print(f"  Database: {db}")
    console.print(f"  Endpoint: http://{host}:{port}")
    console.print()

    # Import and run the API server
    try:
        from replay_engine.api.server import create_app
        import uvicorn

        app = create_app(db)
        uvicorn.run(app, host=host, port=port)
    except ImportError as e:
        console.print(f"[red]Failed to start server:[/] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
