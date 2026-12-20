# Synapse World

An interactive AI civilization simulator and multi-agent experimentation
platform: a deterministic, event-driven society of citizens that runs fully
offline, with budget-controlled LLM reasoning layered on top for decisions
that genuinely need it.

Full build specification: `docs/ENGINEERING_BLUEPRINT.md` (converted from
the attached engineering guide). Phase plan and status:
[`ROADMAP.md`](ROADMAP.md) · [`PROGRESS.md`](PROGRESS.md) ·
[`ARCHITECTURE.md`](ARCHITECTURE.md).

## Status

**Phase 1 of 5 in progress.** The deterministic world engine (map, citizens,
economy, pathfinding, utility-based local decisions, validated interventions,
snapshots, a headless CLI) is implemented and tested. No API, UI or AI layer
yet — see `ROADMAP.md`.

## Repository layout

```
packages/domain/synapse_domain/   deterministic simulation rules (no deps)
tests/domain/                     unit, property-based and determinism tests
docs/                             engineering blueprint, architecture notes, ADRs
```

`apps/web`, `apps/api`, `packages/ai`, `workers`, `migrations`, `scenarios`,
`benchmarks`, `infra` are created as each phase reaches them (see
`ROADMAP.md`), per the guide's "implement complete, functional features
incrementally" instruction — not scaffolded empty ahead of need.

## Quickstart (Phase 1: domain engine only)

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q
uv run python -m synapse_domain.cli --scenario water_crisis --ticks 1000
```

The CLI prints periodic metric samples and a final state hash; the same
seed always reproduces the same hash (see `tests/domain/test_determinism.py`).

## Scenarios implemented

- `baseline` — two settlements, twelve citizens, ordinary regeneration.
- `water_crisis` — water regeneration drops 60% at tick 100.
- `trade_boom` — a new food deposit appears and trade friction falls at tick 50.

(`trust_breakdown` needs the trust graph / negotiation protocol — Phase 3/4.)

## License

Not yet set — decide before any public release (see `ROADMAP.md` → Phase 5
release checklist).
