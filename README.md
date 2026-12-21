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

The simulator includes a deterministic offline society, civic services and daily
schedules, budget-constrained AI decisions and conversations, persistent
episodic and semantic memory, a React/Three.js 3D world, research studios,
and checkpoint branching.

See [PROGRESS.md](PROGRESS.md) for verification and outstanding work. The
PostgreSQL integration suite requires an isolated test database.

### Inference and deployment access

All inference categories share each provider's rolling 24-hour call and
reserved-token budget. Dialogue may consume at most one-third of either
provider budget, with local fallback conversations when the quota is exhausted.
Reservations are conservative token estimates charged before sending. The ledger
records provider-reported token usage when supplied and charges at least the
reserved amount (or the reported amount, if larger).

Use `PROVIDER_DAILY_CALL_CAPS` and `PROVIDER_DAILY_TOKEN_CAPS` (JSON objects) to
configure per-provider quotas. Paid Claude inference additionally requires a
positive spend cap and a conservative price ceiling per million tokens. For deployed instances, set `REQUIRE_MUTATION_AUTH=true`
and `MUTATION_API_TOKEN` to a private token. The browser prompts for the token
when a protected mutation receives HTTP 401.

## Civilization features

New worlds have individual ambitions, savings targets, career progression,
public elections and policy, income taxes and relief, business ownership,
civic staffing incentives, relationship groups, and trade/rivalry between
settlements. Resources and credits are conserved, including savings and public
spending. Existing worlds continue using their prior simulation rules for
recovery compatibility.

The world tools expose citizen follow and history, civic building inspection,
wealth/crime/density/wellbeing overlays, pause and 1×/5×/10× speed, event
navigation, named checkpoints and checkpoint playback. Create matched rule or
hybrid worlds with memory on/off to collect recorded comparisons without
additional inference. The Civilization Studies tab runs paired-seed personality,
scarcity, taxation, and scalability experiments completely offline.

### Isolated Supabase integration tests

The API test suite supports `TEST_DATABASE_ADMIN_URL` for a PostgreSQL role
with database creation privileges. It creates a random `synapse_test_*`
database, migrates it, resets its own tables between tests, and drops it in
fixture teardown. The fixture disables real AI keys and the live deployment's
mutation-token requirement. For tests, use the direct PostgreSQL endpoint with
pgvector, rather than a transaction pooler.

## Repository layout

```
packages/domain/synapse_domain/   deterministic simulation rules (no deps)
apps/api/synapse_api/             FastAPI app, Postgres persistence, world runner
apps/web/                         React + TypeScript + Three.js UI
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
