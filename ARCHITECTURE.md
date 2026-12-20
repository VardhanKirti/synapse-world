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

apps/api/      (Phase 2) FastAPI: commands, snapshots, WebSocket gateway
apps/web/      (Phase 2) React/TS/PixiJS/Cytoscape/ECharts UI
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
