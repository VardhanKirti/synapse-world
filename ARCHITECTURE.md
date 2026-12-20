# Synapse World — Architecture

See `ROADMAP.md` for phases/gates and `docs/ENGINEERING_BLUEPRINT.md` for the
full build spec this implementation follows.

## Layering (domain / application / infrastructure / presentation)

```
packages/domain/synapse_domain/   <- pure simulation rules, zero I/O, zero deps
  model.py        world state dataclasses (TileMap, Citizen, Settlement, ...)
  rng.py          SplitMix64 — portable, hashable, snapshot-able PRNG
  worldgen.py     seeded procedural generation (terrain, settlements, citizens)
  pathfinding.py  A* + terrain-version-keyed LRU route cache
  policy.py       utility-scored local decision layer (role behaviours)
  commands.py     validated interventions (the only external write path)
  engine.py       the tick: commands -> regen -> needs -> acts -> upkeep
  metrics.py      survival/health/Gini/etc. metric definitions
  serialize.py    canonical JSON + snapshot round-trip + state hash
  cli.py          headless runner for demos/benchmarks

apps/api/synapse_api/   FastAPI: commands, snapshots, WebSocket gateway, world runner
  config.py      environment-driven settings
  db.py          async SQLAlchemy engine/session
  models.py      ORM models (worlds, events, snapshots, citizens, commands)
  schemas.py     Pydantic request/response models
  repo.py        all SQL (advisory lock, CRUD, SKIP LOCKED queue claim)
  runner.py      WorldRunner (the only caller of Engine.step) + RunnerRegistry
  ws.py          WebSocket connection manager (fan-out, slow-client resync)
  routes.py      REST + WS endpoints
  main.py        app factory + lifespan
  migrations/    Alembic

apps/web/      React/TS/PixiJS vertical slice (Phase 2); Cytoscape/ECharts land in Phase 4
packages/ai/   (Phase 3) inference gateway, memory retrieval, provider adapters
workers/       (Phase 2/3) world runner process, inference worker
```

The domain package imports nothing from FastAPI, a model SDK, or any
network/database library — this is enforced by it having **zero third-party
dependencies** (`packages/domain/pyproject.toml`), not just by convention.

## Tick order (authoritative; `engine.Engine.step`)

1. **Commands** — due scenario-scheduled commands for this tick, then
   externally submitted commands sorted by sequence number. Each command is
   validated and applied atomically or rejected with a reason; nothing is
   partially applied.
2. **Regeneration** — every `regen_period` ticks, each resource's world-level
   budget (`env.regen[resource]`) is distributed to the least-full tiles
   first, capped by each tile's capacity. This makes a scenario like "water
   regeneration drops by 60%" a true global scarcity instead of a per-tile
   rate that gatherers can outrun by spreading out.
3. **Needs** — hunger/thirst rise, health reacts to starvation/dehydration or
   recovers when needs are low; death is a terminal, logged event.
4. **Per-citizen act** — in a rotating fair order (`tick % n` offset) so no
   citizen is systematically first or last: opportunistic consumption, plan
   interruption for a newly urgent need, else continue or start a plan via
   the utility `Planner`, then execute one step of it (move, or perform the
   action at the destination).
5. **Upkeep** — settlement integrity decay, storage spoilage above capacity,
   bounded supply/demand price adjustment.
6. Tick and state version increment.

Running the same initial `WorldState` through the same ordered command
stream always yields the same `state_hash` (SHA-256 of canonical sorted-key
JSON) — verified by `tests/domain/test_determinism.py` and a 10,000-tick
acceptance run (see below).

## Decision layer (Phase 1: rule-based only)

`policy.Planner.decide` builds a short list of weighted `Candidate`s (forced
rest, eating, drinking, securing a depleted need, role-specific work) using
needs, personality traits and role goals; applies a small seeded jitter so
ties break reproducibly, not by candidate list order; then tries each
best-first until one actually produces a `Plan` (a reachable tile, an
affordable trade, a stocked resource). Every decision — including the chosen
plan, the discarded alternatives and their scores — is recorded on
`Citizen.decision` for the future inspector UI.

This layer is deliberately the *entire* intelligence in Phase 1. Per the
guide's §4/§6 instruction, an LLM is reserved for decisions that "genuinely
require contextual reasoning"; Phase 3 adds a cloud deliberation layer that
is triggered only for meaningful novelty and never required for the
simulation to keep running.

## Commands = the only write path

`commands.py` validates every parameter against an explicit allow-list
(`_only`) and bounded ranges before touching state (e.g. `set_regeneration`
rejects an out-of-range amount; `spawn_deposit` rejects an area with no
eligible tiles). This is the mechanism behind the guide's "never allow
anything to directly modify authoritative world state without validation" —
currently enforced against hand-authored and scenario-scheduled commands;
Phase 3 routes validated AI proposals through the identical `apply_command`
function, so AI-sourced and human-sourced writes are checked the same way.

## Conservation invariant (used as the main correctness oracle)

For every resource `r`: `total(r) == initial_total(r) + produced(r) -
consumed(r)` must hold after every tick, where `total` sums tile stock,
settlement storage and citizen inventory. `produced`/`consumed` are
incremented at every single place resources are created or destroyed
(harvest, trade, eat/drink, repair, spoilage, intervention commands). This
single invariant catches most logic bugs (double-spends, phantom creation,
lost inventory on a failed action) without needing to enumerate every
possible bug by hand. Credits have the same ledger
(`total_credits == initial_credits`, since trading only moves value between
citizens and settlement treasuries).

## Performance (targets from the guide, measured — not claimed — this
session)

Measured on this container's CPU, `baseline` scenario, 300-tick runs (except
the 10k-tick row):

| Citizens | Avg tick time | Notes |
|---|---|---|
| 12 | 0.29 ms | default population |
| 50 | 1.34 ms | |
| 100 | 2.68 ms | guide's p95 target is <50 ms at 100 citizens — met with large margin |
| 500 | 133 ms | P3 stress mode; exceeds budget — planner work (`known_tiles`, scouting scan) is the suspect, not yet profiled |
| 12 (10,000 ticks) | 1.40 ms avg | zero invariant violations; identical-seed re-run produced the same state hash |

Numbers are from one machine, one run each — treat as a rough order of
magnitude, not a benchmark report. Phase 4 adds the seeded, multi-run
benchmark harness the guide specifies (§16) with proper statistics.

## Phase 2: persistence, API and the world runner

### Postgres schema (Alembic, `apps/api/synapse_api/migrations`)

`worlds`, `events` (PK `(world_id, seq)`), `snapshots` (PK `(world_id,
tick)`), `citizens` (a denormalized per-citizen mirror written alongside
snapshots, for `GET .../citizens/{id}` without loading a whole snapshot),
`commands` (unique `(world_id, idempotency_key)`, plus `kind`/`params`/
`seq`/`tick`/`error` — the guide's schema listing was a summary; these
columns are what actually makes the queue and crash-recovery work, not
decoration). `decisions` and `usage_ledger` are deliberately **not**
created yet — they're Phase 3 tables with nothing to write to them until
the provider adapters exist; adding empty schema now would just be dead
weight to maintain.

### World runner: ownership, the command queue, and crash recovery

`runner.WorldRunner` is the **only** caller of `Engine.step` (ARCHITECTURE's
domain/application boundary, enforced in practice: nothing else imports
`synapse_domain.Engine`). One `WorldRunner` per live world, holding a
Postgres advisory lock (`pg_try_advisory_lock`, keyed off the world's UUID)
on a dedicated connection for its whole lifetime — this *is* the "one
writer per world" guarantee from the guide, not just a convention.

Each tick: claim due commands with `SELECT ... FOR UPDATE SKIP LOCKED`
(so two runner instances can never claim the same command — relevant if a
crashed process's row lock hasn't been released yet), call `Engine.step`,
bulk-insert the resulting events (`ON CONFLICT (world_id, seq) DO NOTHING`
— see below), update `worlds.tick/version`, snapshot every
`snapshot_every_ticks` (default 100), and broadcast a delta over the
WebSocket manager.

**Crash recovery** (guide §11 acceptance: "kill runner mid-tick, restart,
verify no duplicate transfer") is the one piece of Phase 2 that didn't work
on the first pass — a dedicated integration test
(`tests/api/test_recovery.py`) caught a real `UniqueViolationError`:
restarting from a snapshot taken before the last committed tick replayed
ticks whose events were already durably stored, with the engine's internal
sequence counter starting over from the snapshot's value. The fix,
matching the guide's own "Load nearest snapshot, apply committed events in
sequence" (§11 "Replay and branching"): `WorldRunner.start()` now calls
`_catch_up`, which re-ticks the loaded engine from the snapshot's tick to
the world's last known tick using the *same commands* (looked up by the
tick their outcome event recorded), discarding the resulting events rather
than re-persisting them — the domain engine's determinism guarantee (see
"Conservation invariant" above) means this reproduces the identical event
stream bit-for-bit, so nothing is duplicated or lost. `append_events`'s
`ON CONFLICT DO NOTHING` is a second layer of defense on top of this, not
a substitute for it — guide §03's "idempotent result application".

### WebSocket delta contract

A delta carries both the tick's domain events *and* every citizen's
current `{id, pos, alive, action}`. The events alone are not enough to
animate anything: ordinary movement (walking toward a destination) emits
no domain event — only semantic actions (gathered, sold, ate, ...) do. At
12 citizens, sending every citizen's position each tick is simplest and
cheap; this is flagged in ROADMAP.md as a real diffing/compaction task if
it becomes a bandwidth problem at higher populations (P3 stress mode).

### Frontend (`apps/web`)

Vite + React + TypeScript. `useWorldStream` owns the WebSocket connection
(snapshot on connect, deltas after, exponential-backoff-with-jitter
reconnect); a small `zustand` store (`store.ts`) holds the live citizen
map so PixiJS's own ticker reads from it directly instead of React
re-rendering every frame (guide §12: "Do not rerender React for every
sprite frame"). `PixiMap.tsx` draws terrain once per map load and citizen
dots every ticker frame; positions are snapped to the tile grid rather
than interpolated between ticks in this slice — correct, not yet polished
(see ROADMAP.md gaps).

## Phase 3: the AI gateway (model output never touches the engine directly)

`apps/api/synapse_api/ai/` sits entirely in the application layer — the
domain engine still imports nothing AI-related and runs with zero
providers configured, exactly as before. The only thing the domain layer
gained is `Directive`/`ai_directive`: a normal validated command, handled
by the normal command pipeline, that queues a one-shot proposal on a
citizen for the planner to realize (or discard) on its very next decision.

```
tick N  : WorldRunner._tick_once() steps the engine, persists events,
          then calls DeliberationOrchestrator.maybe_trigger(state, world_id)
          — a *synchronous*, no-I/O scan of citizens for "meaningful
          novelty" (repeated failure, scarcity crisis). Each match spawns
          a background asyncio.Task and the method returns immediately;
          tick N's loop iteration is not slowed by this at all.
background: the task opens its own DB session, asks AIGateway.propose()
          to route the request through ROUTING's ordered provider list,
          reserving a budget slot via BudgetLedger before ever calling a
          provider. A legal response becomes an `ai_directive` command
          (repo.enqueue_command) — the same queue every user intervention
          command goes through.
tick N+k: WorldRunner claims the queued ai_directive like any other
          command; Planner._realize_directive rechecks it's still legal
          (citizen alive, action still makes sense) before acting on it,
          and clears it either way — a stale or now-illegal proposal just
          falls back to local policy, never retried.
```

This is why the tick loop's 0.5s cadence (guide's "2 ticks/sec") is
completely decoupled from a provider's real latency (which can be seconds,
or 15s on a timeout): nothing in the tick path ever awaits network I/O.

`BudgetLedger` (`ai/budget.py`) is the only thing standing between "a
provider key is configured" and "a provider is actually called": every
reservation is a row in Postgres `usage_ledger`, checked against both an
evenly-spaced per-provider slot interval and a rolling 24-hour attempt cap
— so budget state survives an API process restart, and two world runners
in the same process can't double-spend the same slot.

## Phase 3: memory and retrieval

`apps/api/synapse_api/memory/` generates one `Memory` row per tick for each
event matching a small template table (`store.generate_memories`) — plain
Python, no I/O, called right after `repo.append_events` in the same
transaction. Embedding happens separately (`store.embed_pending`), batched
and best-effort: if `LocalEmbedder` can't load (no model downloaded, or no
`sentence-transformers` installed), rows simply keep a `NULL` embedding
forever and retrieval falls back to lexical-only — nothing crashes, nothing
blocks the tick loop.

`store.retrieve()` is what the AI orchestrator calls before building a
`DecisionRequest`: it fetches each citizen's own memories (scoped by
`world_id`+`citizen_id` before any ranking happens), combines a Postgres
full-text search (`ts_rank`) with a pgvector cosine-distance search via
reciprocal rank fusion, and falls back to "most important, most recent" if
neither ranking matches anything. The result becomes `evidence`/
`evidence_ids` on the request — the model actually sees relevant past
context, and `evidence_ids` records exactly which memories informed a
decision (for later audit, not as proof the model "really" reasoned about
them — guide §07's acceptance note applies here too).

## Negotiation protocol

`Offer` (guide §06) lives entirely in the domain layer, same as every other
piece of state — no AI involvement by default. `propose_trade` creates it
on the *recipient's* `pending_offer`; `respond_trade` is the only thing
that reads or clears it, so there is never more than one offer in flight
per citizen to reason about. Accept re-validates both inventories at the
moment of acceptance (not at proposal time) and applies the swap
atomically — either both transfers happen or neither does. Counter flips
`from_id`/`to_id` and increments `counter_count`, capped at two rounds per
the guide ("Limit to two counteroffers"); an offer past its `expires_tick`
can no longer be accepted or countered, only implicitly dropped the next
time anyone tries to act on it.

What's deliberately *not* here yet: nothing decides which citizens should
negotiate with each other or when. The guide's "rare disagreements may
request a single LLM proposal" implies this protocol is meant to be driven
by citizen behavior (mediators brokering surplus/deficit trades, AI
stepping in only when local rules can't resolve something) — that
decision logic is future work, tracked in ROADMAP.md.

## Why a modular monolith (ADR-0001)

See `docs/adr/0001-modular-monolith.md`. Summary: one world runner process
owns all mutation behind a single advisory lock per world; API processes
never mutate state directly; additional services are added only when
contention is measured, not anticipated.

## State model notes

- All quantities are integers (needs/health/energy on a 0–1000 scale) — no
  floating point, so the same computation gives the same result on any
  machine.
- `TileMap.neighbours` returns N, E, S, W in a fixed order and A* breaks ties
  by `(f, g, tile_index)` — both are required for determinism, since Python
  dict/set iteration order is insertion-dependent and heap ties are
  otherwise arbitrary.
- `Rng` is a single 64-bit integer; `derive(label)` produces an independent
  child stream without advancing the parent, for future per-citizen or
  per-system streams without coupling their sequences.
</content>
