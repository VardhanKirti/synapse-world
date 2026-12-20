# Synapse World — Progress Log

Most recent entry first. Each entry: what shipped, what was tested, what's
next. See `ROADMAP.md` for phase gates and `ARCHITECTURE.md` for design.

## 2026-12-20 — Phase 1 vertical slice: deterministic world engine

**Shipped**

- `packages/domain/synapse_domain`: world model, SplitMix64 RNG, seeded
  procedural world generation (terrain via value noise, two connected
  settlements, 12 citizens in the guide's exact 4/2/2/2/1/1 role split), A*
  pathfinding with a terrain-version-keyed cache, utility-scored local
  decision layer per role, validated intervention commands, the tick engine,
  metric definitions (survival, health, Gini, per-resource totals), canonical
  serialization + state hashing, and a headless CLI runner.
- Three scenario presets wired from the guide: `baseline`, `water_crisis`,
  `trade_boom`.
- `uv` workspace (`pyproject.toml` + `packages/domain/pyproject.toml`) with a
  dev dependency group (pytest, hypothesis, ruff, mypy). `uv sync` succeeds
  from a clean environment.

**Tested**

- 26 automated tests: determinism (identical seed/commands ⇒ identical
  hash), Hypothesis property tests over random seeds checking per-tick
  invariants (non-negative needs/stocks, resource conservation, credit
  conservation, citizens always on walkable in-bounds tiles), pathfinding
  unit tests including cache invalidation on terrain change, command
  validation (range/unknown-parameter rejection, sequencing), Gini edge
  cases, snapshot round-trip + continuation-after-restore, worldgen role
  allocation and reachability, CLI smoke test. `uv run pytest -q` →
  **25 passed** (plus the dedicated 10k-tick script below, run separately
  since it's a multi-second soak rather than a unit test).
- Dedicated 10,000-tick randomized acceptance run (`baseline`, seed 99):
  zero conservation/invariant violations at every tick; re-running the same
  seed for 10,000 ticks produced an identical state hash both via step-by-step
  checking and via a separate fresh `Engine.run(10000)` call.
- Tick-time measurement at 12/50/100/500 citizens — see `ARCHITECTURE.md` →
  Performance. 100-citizen p95 target (<50 ms) met with large margin
  (2.68 ms avg); 500-citizen stress mode (P3, not required for Phase 1 gate)
  measured at 133 ms/tick and flagged as a future profiling target rather
  than silently left unmeasured.

**Decisions made independently (logged per the guide's §2 instruction)**

- World-level per-period regeneration budget (distributed to emptiest tiles
  first) instead of a flat per-tile rate, so scarcity scenarios have a
  measurable global effect. Recorded as ADR-0001's companion note in
  `ROADMAP.md` → "Open decisions resolved independently".
- SplitMix64 over `random.Random` for portability to a future TypeScript
  replay engine and because its entire state is one hashable integer.

**Known gaps (carried forward, not silently dropped)**

- Trust graph, negotiation protocol, mediator/steward-specific behaviour,
  and the `trust_breakdown` scenario — scoped for Phase 3/4 alongside the AI
  decision layer, per `ROADMAP.md`.
- Persistence is in-process only (Python dict snapshot); Postgres schema is
  Phase 2.
- This sandbox has no Docker/Postgres/browser, so Phase 2's API/UI slice
  needs to run against Vardhan's machine. Flagged to Vardhan in-thread.

**Next**

- Begin Phase 2: Postgres schema + migrations (`events`, `snapshots`,
  `commands`, `citizens`, `worlds` per §11), FastAPI command/query endpoints,
  WebSocket stream, and the first PixiJS map render — gated on Vardhan's
  go-ahead per-thread conventions before anything is pushed/merged.
</content>
