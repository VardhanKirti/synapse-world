# Synapse World — Roadmap

Source of truth for scope: `docs/ENGINEERING_BLUEPRINT.md` (converted from the
attached `.docx`). This file tracks phases, dependencies, risks and gates.
Update it at the end of every phase; do not let it drift from reality.

## Phases

| Phase | Weeks (guide) | Scope | Depends on | Gate |
|---|---|---|---|---|
| **1. World engine** ✅ | 1–3 | Deterministic tick engine: map, citizens, economy, A*, utility policy, interventions, snapshots, CLI runner | none | 10,000-tick randomized run with zero invariant violations; identical seed ⇒ identical hash; p95 tick time measured at 12/50/100/500 citizens |
| **2. Full stack** ✅ | 4–6 | FastAPI command/query API, Postgres persistence (events, snapshots, commands), WebSocket stream, React+PixiJS map UI, reconnect handling | Phase 1 | Reload/replay and live UI converge; restart recovers from snapshot with no duplicate transfers |
| **3. AI depth** | 7–9 | Typed decision contract, fake-provider pipeline, Groq/Gemini/Claude adapters, budget ledger + paced scheduler, local embeddings, hybrid memory retrieval, evidence inspector | Phase 2 | Zero invalid actions and zero over-budget attempts in fault-injection tests |
| **4. Experience** | 10–12 | Intervention drawer, scenario presets UI, trust graph (Cytoscape), heatmaps, ECharts dashboards, branching/checkpoints, benchmark harness, baselines A–D, ablations | Phase 3 | First-time user completes a scenario and exports a comparison unaided |
| **5. Release** | 13–14 | OpenTelemetry/Prometheus/Grafana, security hardening, load tests, accessibility pass, static replay deployment, architecture diagrams, README, demo recording | Phase 4 | No unexplained UI states, no secrets, no mandatory paid calls, reproducible offline replay |

Stretch (P3, only after P0–P2 acceptance): local LLM via Ollama, learned
local policy distillation, 100–500 citizen stress mode, advanced diffusion.

## Phase 2 — done this session (2026-12-20, same day as Phase 1)

- [x] `apps/api/synapse_api`: FastAPI app — `/health`, `/scenarios`, `POST
      /worlds`, `GET /worlds/{id}`, `POST /worlds/{id}/commands` (idempotent
      via a unique `(world_id, idempotency_key)` constraint), `GET
      /worlds/{id}/events`, `GET /worlds/{id}/citizens/{cid}`, `GET
      /worlds/{id}/metrics`, `GET /budget` (stub, real shape — see Phase 3
      gap below), `WS /worlds/{id}/stream`.
- [x] Postgres schema (`worlds`, `events`, `snapshots`, `citizens`,
      `commands`) via Alembic migrations, applied against a real
      `pgvector/pgvector:pg16` container and exercised by 16 integration
      tests (not mocked).
- [x] World runner: one writer per world behind a Postgres advisory lock,
      `SELECT ... FOR UPDATE SKIP LOCKED` command queue, periodic snapshots,
      and a **crash-recovery catch-up replay** — restarting a runner from a
      snapshot taken before the last committed tick re-ticks the engine
      through the gap using the same commands (looked up by outcome tick),
      relying on the domain engine's determinism guarantee to reproduce the
      identical event stream rather than duplicating or losing anything.
      This is a correctness property the guide explicitly calls for (§11
      "Kill runner mid-tick, restart and verify no duplicate transfer") and
      it was **not working on the first attempt** — the integration test
      caught a real `UniqueViolationError` from a naive restart, which is
      exactly what that test is for.
- [x] WebSocket stream: snapshot-then-delta contract: each delta carries
      both domain events and every citizen's current position/action (the
      latter needed because routine movement emits no domain event of its
      own — only semantic actions do).
- [x] `apps/web`: React + TypeScript + PixiJS vertical slice — a seeded
      terrain render, moving citizen dots driven by the WebSocket stream,
      a citizen inspector panel, reconnect with exponential backoff. Builds
      clean (`tsc -b && vite build`) and lints clean (oxlint).
- [x] `docker-compose.yml` + `apps/api/Dockerfile` + `infra/init-extensions.sql`.

### What's verified vs. not, plainly

- The Postgres schema, migrations, REST API, command queue, crash-recovery
  replay and WebSocket stream were all run against a **real** Postgres
  container in this session (not mocked) — 16 integration tests, plus a
  manual end-to-end smoke test (`uv run synapse-api` against the same
  container, hitting it with `curl`, watching ticks advance and metrics
  update).
- The frontend **compiles and lints cleanly** but was **not visually
  verified in a browser** — this sandbox has no reachable browser for
  `localhost` (the project's built-in browser tool runs on Vardhan's own
  machine, not this container, and can't reach a server running here).
  Vardhan should run `npm run dev` (with the API running) and confirm the
  map/citizens actually render as expected; treat the UI as "should work,
  unseen" until then.
- `docker compose build` could **not** be run to completion in this sandbox:
  its Docker daemon's build network doesn't share this session's web proxy,
  so neither `pip install uv` nor pulling `ghcr.io/astral-sh/uv` could
  reach the real internet from inside a build container here (direct `docker
  pull` of ordinary Docker Hub images worked fine — only this specific path
  didn't). This is a sandbox artifact, not expected to affect Vardhan's
  machine. **Please run `docker compose up --build` once and tell me if
  anything in the Dockerfile needs adjusting** — it follows the standard
  `uv`-in-Docker pattern but is unverified end-to-end.

## Phase 1 — done this session

- [x] `packages/domain/synapse_domain`: pure-Python, dependency-free domain
      package (world model, RNG, A*, utility policy, command validation,
      tick engine, metrics, canonical serialization, headless CLI).
- [x] Three scenarios wired from the guide's presets: `baseline`,
      `water_crisis`, `trade_boom`. (`trust_breakdown` needs the trust graph
      and negotiation protocol — phase 3/4; tracked below.)
- [x] 26 automated tests (unit, property-based with Hypothesis, determinism,
      serialization round-trip, CLI smoke test) — all passing.
- [x] 10,000-tick randomized acceptance run: zero conservation or invariant
      violations, deterministic re-run produces an identical state hash.
- [x] Tick-time measurement at 12/50/100/500 citizens (see
      `ARCHITECTURE.md` → Performance).
- [ ] `uv.lock` committed once this repo is pushed with network access
      (this container could resolve packages but had no git remote to
      commit against yet — see Risks).

### Known gaps carried into Phase 2/3 (explicitly scoped, not silently dropped)

- **Trust graph & negotiation protocol** (§06–07 of the guide): citizens do
  not yet track trust or run the offer/counter-offer protocol. Needed before
  `trust_breakdown` scenario and the relationship graph UI.
- **AI decision layer** (§07–10): the typed proposal contract, provider
  adapters, budget ledger and memory retrieval are Phase 3 work by design —
  Phase 1 is deliberately AI-free so the simulation's substrate is provably
  correct before any nondeterministic input is layered on.
- **Mediator/steward behaviours**: currently fall back to generic labour.
  Dispute resolution and community policy proposals depend on the
  negotiation protocol above.
- **Persistence**: ~~snapshots serialize to/from a Python dict today~~ —
  done in Phase 2: full Postgres schema, Alembic migrations, SKIP LOCKED
  command queue, crash-recovery catch-up replay.

### Known gaps carried into Phase 3 (explicitly scoped, not silently dropped)

- Everything in "AI decision layer" and "Trust graph & negotiation
  protocol" above, unchanged — still Phase 3/4 by design.
- `GET /budget` is a stub with the final response shape but no real
  provider accounting — intentional: there is no usage to account for until
  Phase 3's provider adapters exist. Building the real `usage_ledger` table
  now would mean a schema nobody writes to yet.
- The world runner is a single in-process registry (`RunnerRegistry`) inside
  the API process, not yet the separate "world runner" process the guide's
  architecture diagram shows. This matches the guide's "start one world
  runner... add partitions only after measuring contention" — splitting it
  out now would be premature given there's no load to justify it yet. The
  advisory-lock mechanism already makes this safe to split later without a
  schema change.
- No OpenTelemetry/Prometheus/structured logging yet (Phase 5).
- PixiJS citizen movement snaps per tick rather than interpolating smoothly
  between tiles (guide §12 "Pixi ticker for interpolation") — correct but
  not polished; a Phase 4 visual pass, not a correctness gap.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Per-citizen planning (`known_tiles`, scouting scan) is O(role-specific work) per citizen per tick; measured 133 ms/tick at 500 citizens vs the 50 ms p95 target at 100 citizens (100 citizens measured at 2.7 ms/tick, well inside target) | Stress mode (P3) would need profiling/spatial indexing before use | Already isolated behind the `Planner`/`PathCache` boundary; defer optimization until Phase 4 benchmarking, per the guide's "profile before optimizing" instruction |
| `.docx` blueprint is the only source of the full spec; any detail pandoc dropped (noted at conversion time: title/header/footer text only, no body content) | Low — only decorative header/footer lines were dropped | Converted copy kept at `docs/ENGINEERING_BLUEPRINT.md` for diffing against the original if questions arise |
| This container builds the repo under `/home/user/sw` and syncs it to the `E:\Synapse World` folder on Vardhan's PC after each session; there is no git remote yet | A desync between this session's work and the Windows copy if both are edited concurrently | Keep the Windows folder as the single working copy going forward once copied; `git init` there so Vardhan can diff/commit locally |
| `docker compose build` could not be completed inside this sandbox (its Docker build network can't reach pypi.org/ghcr.io, unlike this session's own proxied network) | The Dockerfile/compose file are unverified end-to-end, though every piece was tested directly via `uv run` against the same dockerized Postgres | Moot for now — Vardhan doesn't have Docker installed. `docker-compose.yml`/`Dockerfile` are kept for anyone who does, but the actual path forward is a hosted Postgres (Neon or Supabase, both support pgvector) via `DATABASE_URL`; `docker compose build` stays unverified until/unless Docker is set up later |
| The frontend was never rendered in an actual browser (no browser reachable from this container) | A visual bug (e.g. coordinate math, color, layout) could exist despite clean `tsc`/lint | Ask Vardhan to run `npm run dev` and look at it; this is flagged, not silently assumed to work |

## Open decisions resolved independently (per the guide's §2 instruction)

- **Package layout**: `uv` workspace with `packages/domain` as an
  installable, dependency-free package, matching the guide's `packages/domain`
  path and the "domain imports no FastAPI or model SDK" rule.
- **RNG**: SplitMix64 over a single 64-bit integer state (not Python's
  `random`) so simulation state is portable to a TypeScript replay engine and
  trivially hashable/snapshot-able.
- **Resource regeneration**: modeled as a world-level per-period budget
  distributed to the least-full tiles first, rather than a flat per-tile
  rate — this is what makes `water_crisis`'s "regeneration drops by 60%"
  actually bite as a global scarcity rather than being absorbed by whichever
  tile a citizen happens to be standing on.
</content>
