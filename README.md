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

**Phases 1–2 of 5 done.** The deterministic world engine, Postgres
persistence, FastAPI command/query API, world runner (with crash-recovery
replay), WebSocket stream, and a React/PixiJS vertical slice are all
implemented and tested. No AI layer yet — see `ROADMAP.md`, including two
things only Vardhan can verify from this session: the Docker build
(`docker compose up --build`, unverified in the sandbox this was built in)
and the frontend's actual on-screen appearance (never rendered in a
browser from that sandbox).

## Repository layout

```
packages/domain/synapse_domain/   deterministic simulation rules (no deps)
apps/api/synapse_api/             FastAPI app, Postgres persistence, world runner
apps/web/                         React + TypeScript + PixiJS UI
tests/domain/, tests/api/         unit/property/determinism tests; integration tests (real Postgres)
docs/                             engineering blueprint, architecture notes, ADRs
infra/                            docker-compose init scripts
```

`packages/ai`, `workers`, `scenarios`, `benchmarks` are created as each
phase reaches them (see `ROADMAP.md`), per the guide's "implement complete,
functional features incrementally" instruction — not scaffolded empty
ahead of need.

## Quickstart

Requires Python 3.12+, [`uv`](https://docs.astral.sh/uv/), and Node 20+.

Postgres: either run it locally via `docker compose up -d postgres` (needs
Docker), or use a free hosted Postgres with pgvector support (e.g.
[Neon](https://neon.tech) or [Supabase](https://supabase.com) — both offer
it) and set `DATABASE_URL` to its connection string. Either way, the
`vector` extension must exist on the database (`infra/init-extensions.sql`
does this automatically for the local/Docker path; on a hosted provider,
run `CREATE EXTENSION IF NOT EXISTS vector;` once yourself, or use their
dashboard toggle for it if they offer one).

```bash
export DATABASE_URL=postgresql+asyncpg://...   # from Neon/Supabase, or the local default below
cd apps/api && alembic upgrade head && cd ../..
uv sync --all-packages
uv run synapse-api                # API on :8000

cd apps/web && npm install && npm run dev   # UI on :5173
```

Domain-only (no Postgres needed):

```bash
uv run pytest tests/domain -q
uv run python -m synapse_domain.cli --scenario water_crisis --ticks 1000
```

Full test suite (needs Postgres reachable at `localhost:5432`, user/db
`synapse`/`synapse` — see `tests/api/conftest.py`):

```bash
uv run pytest -q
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
