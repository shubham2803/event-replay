# Deterministic Replay & Debugging Engine

A CLI-first tool for **deterministic replay of business-level decisions** in backend applications.

## Purpose

Enable offline debugging by replaying production decisions:

- **Reproduce bugs** without live infrastructure
- **Validate invariants** over historical execution
- **Debug correctness failures** in complex workflows

## Requirements

- Python >= 3.12
- Docker (optional, for containerized usage)

## Installation

```bash
# Install from source
pip install -e .

# With dev dependencies
pip install -e ".[dev]"

# With framework adapters
pip install -e ".[adapters]"
```

## Quick Start

### Run a scenario

```bash
# Execute the happy path example
replay-engine run examples/inventory/scenarios/happy_path.py

# Execute the oversell bug scenario
replay-engine run examples/inventory/scenarios/oversell_bug.py
```

### Replay recorded commands

```bash
# Full replay
replay-engine replay --db ./events.db

# Replay specific correlation ID
replay-engine replay --db ./events.db --correlation REQ-123

# Stop at first failure
replay-engine replay --db ./events.db --until-failure
```

### Inspect events

```bash
# List all commands
replay-engine inspect --db ./events.db

# Show specific command details
replay-engine inspect --db ./events.db --command CMD-456
```

### Optional API server

```bash
# Start read-only inspection API
replay-engine serve --db ./events.db --port 8080
```

## Docker Usage

```bash
# Build and run
docker compose up --build

# Run a scenario
docker compose run --rm replay-engine run examples/inventory/scenarios/happy_path.py

# Replay from database
docker compose run --rm replay-engine replay --db /app/data/events.db
```

## Architecture

```
[ Transport Layer ]
 (HTTP / CLI / Celery / Cron)
          ↓
       Command
          ↓
  Deterministic Core
          ↓
        Events
          ↓
   Event Store (SQLite)
          ↓
   Replay Engine (offline)
```

## Core Concepts

### Command
Represents **intent** to change business state. Immutable and replayable.

```python
ReserveInventory(sku="SKU-123", qty=2, request_id="REQ-9")
```

### Event
Represents a **fact** that occurred. Append-only and immutable.

```python
InventoryReserved(sku="SKU-123", qty=2)
```

### Deterministic Environment (Env)
Captures nondeterministic inputs for replay:

```python
Env(now=datetime(2025, 1, 12, 10, 31), rand_seed=918273)
```

## Determinism Contract

> Given the same sequence of commands and captured environments,
> the resulting events and state will be identical across executions.

## Project Structure

```
src/replay_engine/
├── core/           # Command, Event, State, Env
├── store/          # SQLite event store
├── replay/         # Replay engine
├── invariants/     # Invariant validation
├── adapters/       # Django, Celery adapters
├── metrics/        # Prometheus metrics
├── api/            # Optional read-only API
└── cli.py          # CLI entry point

examples/inventory/
├── commands.py     # Domain commands
├── events.py       # Domain events
├── state.py        # Domain state
├── invariants.py   # Domain invariants
└── scenarios/      # Example scenarios
```

## Testing

```bash
# Run all tests
pytest tests/ -v

# With coverage
pytest tests/ --cov=replay_engine
```

## License

MIT
