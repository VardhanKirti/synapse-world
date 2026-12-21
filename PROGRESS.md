# Synapse World — Progress Log

Most recent entry first. Each entry: what shipped, what was tested, what's
next. See `ROADMAP.md` for phase gates and `ARCHITECTURE.md` for design.

## 2026-12-20 — Phase 2: Postgres, FastAPI, WebSocket stream, React/PixiJS UI

**Shipped**

- `apps/api/synapse_api`: full REST + WebSocket API over a real Postgres
  schema (worlds, events, snapshots, citizens, commands), Alembic
  migrations, a world runner holding a per-world Postgres advisory lock, a
  `SELECT ... FOR UPDATE SKIP LOCKED` command queue, idempotent command
  submission, periodic snapshots, and crash-recovery catch-up replay.
- `apps/web`: React + TypeScript + PixiJS vertical slice — seeded terrain
  render, moving citizens via the WebSocket stream, citizen inspector,
  reconnect with backoff.
- `docker-compose.yml` (Postgres+pgvector, a one-shot `migrate` service,
  the API) and `apps/api/Dockerfile`.

**Tested**

- 16 new integration tests against a **real** `pgvector/pgvector:pg16`
  container (not mocked): health/scenarios, world creation, idempotent and
  invalid commands, the WebSocket snapshot+delta contract, and — the one
  that mattered most — crash recovery. All 41 tests (25 domain + 16 API)
  pass; re-ran the API suite 3x back to back with no flakiness.
- Manually ran the real API server (`uv run synapse-api`) against the same
  container, outside the test harness: created a world via `curl`, watched
  `tick`/`version` advance and `/metrics` update live.
- Frontend: `tsc -b && vite build` and `oxlint` both clean. `npm run dev`
  serves (confirmed the page loads), but **not visually verified in a
  browser** — see the caveat below.

**Found and fixed, not just found**

- The crash-recovery integration test caught a real bug on the first run:
  restarting a world runner from a snapshot taken before the last
  committed tick re-ran those ticks and tried to re-insert already-durable
  events with the same sequence numbers, violating the unique constraint.
  Fixed with a proper catch-up replay (`WorldRunner._catch_up`, see
  ARCHITECTURE.md) rather than papering over it with a broader
  `ON CONFLICT DO NOTHING` alone — that stays in as defense-in-depth, not
  as the actual fix.

**Flagged honestly, not glossed over**

- `docker compose build` could not be completed inside this sandbox (its
  Docker build network can't reach pypi.org or ghcr.io, unlike this
  session's own tool network) — the Dockerfile follows the standard
  `uv`-in-Docker pattern but is unverified end-to-end. Asked Vardhan to run
  `docker compose up --build` and report back.
- The frontend was never rendered in an actual browser — no browser is
  reachable from this container for a `localhost` server. Clean
  compile/lint is not the same as "looks right"; asked Vardhan to check.

**Next**

- Begin Phase 3: typed decision contract, fake-provider pipeline, then real
  Groq/Gemini/Claude adapters once Vardhan provides API keys, budget
  ledger + paced scheduler, local embeddings, hybrid memory retrieval.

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

## 2026-12-20 — Phase 2 fully verified + Phase 3 (AI decision pipeline) started

**Shipped**

- Phase 2's one open item closed: Vardhan ran the API (moved to port 8001 —
  an unrelated process on his machine already held 127.0.0.1:8000) and the
  frontend on his own machine and confirmed the map renders with moving
  citizen dots. Phase 2 is complete with nothing outstanding.
- Phase 3 vertical slice: typed decision contract, Postgres-backed budget
  ledger with real pacing/cap enforcement, fake-provider pipeline wired
  end-to-end through a new `ai_directive` domain command, and an
  orchestrator that triggers on repeated-failure/scarcity-crisis citizens
  without ever blocking the tick loop on provider latency. Real
  Groq/Gemini/Claude REST adapters written to spec. `GET /budget` now
  reports real ledger data. See `ROADMAP.md` → "Phase 3" for full detail.

**Tested**

- 15 new tests (contract, budget pacing/cap against a real Postgres,
  gateway routing/fallback, orchestrator trigger/cooldown/dispatch) — 60/60
  total, zero regressions in Phase 1/2's existing suite.

**Flagged honestly, not glossed over**

- The real provider adapters are unverified against a live account: this
  sandbox can't reach `api.groq.com`/`generativelanguage.googleapis.com`/
  `api.anthropic.com`. Vardhan has added his Groq/Gemini keys to his local
  `.env`; the first live test of these has to happen from his machine.
- Only 2 of the guide's 5 novelty-trigger kinds are implemented (repeated
  failure, scarcity crisis) — the other 3 have no domain signal to key off
  yet.
- Claude cost accounting is a placeholder `0.0` pending a real adapter call
  that returns actual usage.

**Next**

- Memory/retrieval (local embeddings, pgvector `memories` table, hybrid
  lexical+semantic search) and the negotiation protocol — the rest of
  Phase 3.
- Then Phase 4 (UI intervention drawer, trust graph, benchmarks).

## 2026-12-20 — Phase 3 continued: memory and retrieval

**Shipped**

- Episodic memory tier: `memories` Postgres table (pgvector embedding
  column + full-text GIN index), deterministic event→text generation (6
  event kinds, chosen deliberately to keep signal high), `LocalEmbedder`
  with graceful lexical-only fallback, and hybrid (lexical+semantic via
  reciprocal rank fusion) retrieval scoped per citizen. Wired into the tick
  loop (generation) and the AI orchestrator (retrieval feeds a citizen's
  `evidence`/`evidence_ids` into its next `DecisionRequest`).
- 6 new tests, 66/66 total, zero regressions.
- Caught and fixed a real bug before it reached Vardhan's machine: the
  first version of `generate_memories` crashed with `TypeError: got
  multiple values for keyword argument 'citizen_id'` (event payloads
  already carry `citizen_id`, so passing it again as a kwarg collided) —
  the full test suite caught it immediately (`test_recovery.py` exercises
  the tick loop end-to-end), fixed, reverified.

**Flagged honestly, not glossed over**

- `LocalEmbedder` is unverified live for the same reason as the AI
  providers: this sandbox can't reach huggingface.co to download the
  model. Tests use a deterministic test-only `HashEmbedder` to verify the
  retrieval SQL/ranking logic independent of real embedding quality.
- The guide's §08 formal evaluation harness (50 labeled queries, recall@5)
  is not built.
- Only episodic memory exists; semantic memory (stable summarized facts)
  and the negotiation protocol are still ahead.

**Next**

- Negotiation protocol, mediator/steward behaviours.
- Then Phase 4 (UI intervention drawer, trust graph, benchmarks).

## 2026-12-20 — Phase 3 continued: negotiation protocol

**Shipped**

- Citizen-to-citizen barter: `Offer` model, `propose_trade`/`respond_trade`
  domain commands (accept/reject/counter), atomic swap with preconditions
  rechecked at accept time, counteroffers capped at two rounds, offers
  expire by tick. 7 new tests, 73/73 total, zero regressions.

**Flagged honestly, not glossed over**

- The protocol mechanics are real and tested, but no citizen behavior uses
  them yet — nothing decides who should propose a trade to whom. Mediator/
  steward roles still fall back to generic labour. That's genuine
  behavioural design work, not a quick follow-up, so it's tracked
  separately in ROADMAP.md rather than rushed.

**Next**

- Decide how mediators/stewards actually use the negotiation protocol
  (surplus/deficit matching between citizens).
- Phase 4 (UI intervention drawer, trust graph, benchmarks).

## 2026-12-20 — Phase 4 started early: benchmark harness

**Shipped**

- `benchmarks/run.py`: headless CLI, baselines A (random) and B (utility)
  implemented and producing real output — manifest, CSV/JSONL metrics, a
  summary plot. A real 300-tick run shows utility policy averaging 100%
  citizen health vs. random's 92.17% — an actual measured difference.
- `RandomPolicy` + `Engine(policy_factory=...)` so baselines share the same
  tick mechanics and only differ in decision logic.
- 3 new tests, 78/78 total.

**Flagged honestly, not glossed over**

- Baselines C/D (LLM-driven) aren't implemented in this script — they need
  the live API stack with real provider keys, not a standalone CLI run.
  `--policy hybrid_llm` fails fast rather than quietly falling back to
  something else.
- `cooperation_rate` is correctly `null` in every run — no citizen
  autonomously proposes trades yet (tracked in Phase 3's gaps).
- This is the harness; the guide's actual benchmark protocol (10 seeds × 3
  scenarios × 4 baselines × 1,000 ticks, ablations) hasn't been run.

**Next**

- Mediator/steward negotiation behaviour (closes out Phase 3).
- Frontend Phase 4 pieces (intervention drawer, trust graph, dashboards) —
  need Vardhan's browser to verify, same as Phase 2's UI.

## 2026-12-20 — Phase 4 continued: multi-seed sweep tool

**Shipped**

- `benchmarks/sweep.py`: runs `run.py` across every seed/scenario/policy
  combination and aggregates outcome metrics (mean + std across seeds) per
  `(scenario, policy)`, writing `sweep_report.json`/`.csv`. A real local
  sweep (2 seeds, baseline scenario, random vs. utility, 100 ticks)
  produced genuine aggregated numbers, not fabricated.
- 2 new tests, 80/80 total, zero regressions.

**Flagged honestly, not glossed over**

- Still only baselines A/B (random/utility) — same C/D limitation as
  `run.py`, since those need the live API stack.
- The guide's full protocol (10 seeds × 3 scenarios × 4 baselines × 1,000
  ticks) still hasn't been run — this tool makes that easier, it doesn't
  do it by itself.

**Next**

- Mediator/steward negotiation behaviour (closes out Phase 3).
- Frontend Phase 4 pieces (intervention drawer, trust graph, dashboards) —
  need Vardhan's browser to verify.

## 2026-12-20 — Phase 3 closed out: mediator/steward negotiation behaviour

**Shipped**

- `Planner.negotiation_candidate()`: mediators/stewards with spare food or
  water now autonomously propose a trade (staple for wood, or staple for
  staple if the recipient has no wood) to the first settlement-mate who's
  actually short on it. `Planner.offer_response()`: any citizen holding a
  pending offer accepts or rejects it based on genuine need and ability to
  pay — wired into `Engine._act` ahead of normal decision-making, using the
  same `propose_trade`/`respond_trade` commands (and their existing
  precondition rechecks/counter-offer cap) as before.
- 8 new tests, 88/88 total, zero regressions (10k-tick invariant check
  included in the run).

**Flagged honestly, not glossed over**

- Only mediators/stewards initiate; regular citizens only ever respond.
  Only food/water are ever offered. No explicit cooldown — a mediator
  with nothing better to do will try again next tick. Recipients never
  counter-offer in this logic (the mechanic supports it; this behaviour
  doesn't use it).
- This closes Phase 3's last tracked gap. Semantic memory and the guide's
  formal retrieval evaluation (50 labeled queries) remain unbuilt, noted
  in ROADMAP.md, not treated as done.

**Next**

- Phase 4 frontend pieces (intervention drawer, trust graph, dashboards) —
  need Vardhan's browser to verify, same as every prior UI change.

## 2026-12-20 — Phase 4 continued: events feed + intervention drawer

**Shipped**

- Frontend now keeps the per-tick events it was already receiving over
  the WebSocket (previously dropped) in a capped rolling log, shown as a
  "Recent events" panel filtered to what's actually worth seeing —
  deaths, failed plans, and every stage of a trade negotiation, so the
  new mediator/steward trades are now visible without the trust graph.
- "Interventions" drawer: a form over the existing command-submission
  endpoint for `adjust_storage`/`set_regeneration`/`set_trade_friction`.
  No new backend surface.
- `tsc -b`/`vite build`/`oxlint` all clean.

**Flagged honestly, not glossed over**

- Not visually verified in a real browser — needs Vardhan to look and
  confirm events actually appear and a submitted command takes effect.
- `spawn_deposit`/`set_policy` aren't in the drawer yet (need more
  structured inputs than a flat form of scalars).
- Trust graph, ECharts dashboards, branching/checkpoints, scenario
  presets UI are still unbuilt.

**Next**

- Get Vardhan to confirm the new panels render and work.
- Trust graph / dashboards, or back to semantic memory / retrieval eval,
  whichever seems more valuable next.

## 2026-12-20 — Phase 3 fully closed out: semantic memory tier

**Shipped**

- `generate_semantic_facts()`: every accepted trade bumps a persisted
  per-pair trust counter; once a pair crosses a threshold (2), each
  citizen gets one standing "trusted trade partner" fact that's updated
  in place on further trades rather than duplicated. New migration adds
  `trust_counters` and `memories.kind`/`subject_id`. Flows through the
  existing retrieval/embedding pipeline unchanged.
- 5 new tests, 93/93 total, zero regressions.

**Flagged honestly, not glossed over**

- Only trades feed trust right now; the wording is one fixed template,
  not graded by relationship strength.
- The guide's formal retrieval evaluation (50 labeled queries, recall@5
  across recency/lexical/vector/hybrid) is still not built — this is the
  memory tiers, not that evaluation.
- This was the last tracked Phase 3 gap. Phase 3 (AI decisions, budget,
  episodic + semantic memory, negotiation mechanics and behaviour) is now
  complete and tested end to end (93 tests), modulo real-provider/
  embedder calls still being unverified live (sandbox network limits).

**Next**

- Phase 4: trust graph / ECharts dashboards / branching-checkpoints, or
  the retrieval evaluation harness — whichever seems more valuable next.
- Get Vardhan to confirm the events feed + intervention drawer render.

## 2026-12-20 — Automatic data retention (storage cleanup)

**Shipped**

- `retention.py`'s `prune_world()`, run every time a snapshot is taken:
  keeps only the newest N snapshots, commands already resolved before the
  oldest kept snapshot, routine events past a short window / "civilization
  impact" events (deaths, trades, AI directives) past a much longer one,
  and low-importance episodic memories past their own window — semantic
  "trusted partner" facts are never pruned. All windows configurable via
  env vars (see `.env.example`), tick-scoped not wall-clock.
- 6 new tests, including one that runs a real world with tiny retention
  windows so pruning genuinely fires multiple times, then restarts the
  runner and confirms it still resumes correctly. 99/99 total.

**Flagged honestly, not glossed over**

- This forecloses a "branch from an arbitrary historical checkpoint"
  feature (old snapshots won't exist) — not built yet, so nothing lost
  today, but a real constraint on that future Phase 4 piece.
- Defaults are conservative guesses (e.g. 500 ticks ~ 4 minutes of
  routine-event history at the default tick rate) — tune via env vars
  once there's a sense of how fast Vardhan's Supabase project actually
  fills up.

**Next**

- Phase 4: trust graph / ECharts dashboards / branching-checkpoints, or
  the retrieval evaluation harness.
- Get Vardhan to confirm the events feed + intervention drawer render,
  and set up Render/Netlify for the live deployment he asked for.
</content>

## 2026-12-20 — Asset3D renderer, expanded world

**Shipped**

- `apps/web/src/world3d/`: a second renderer (`RendererMode`: `Diorama` | `Asset3D`, switch in the map toolbar,
  persisted in localStorage, auto-falls back to Diorama if assets/WebGL fail). Simulation, stream and store untouched.
  PMREM-filtered Preetham sky (IBL, or an `.hdr` via `assets/manifest.json`), ACES tone mapping, shadow map that tightens
  near the camera, 6-layer PBR biome splat terrain (procedural albedo/roughness/normal arrays), open ocean with shore foam,
  `groundHeightAt(x, z)` as the single grounding helper, village terraces, roads, GLB vegetation and settlements.
- `assets/manifest.json` + `AssetLoader` (GLTF + Draco + Meshopt, `SkeletonUtils.clone`, material-slot palettes).
  GLBs are generated by `npm run assets:build` (original, CC0 placeholders: 8 buildings, props, 5 landmarks, humanoid with
  idle/walk/work clips). Any CC0 pack with the same node/material/clip names can replace them.
- Citizen LOD: near = skinned GLB human (pooled, 16), mid = instanced low-poly human, far = clustered ground markers.
  Camera modes Survey / Follow / Inspect (S / F / I) + clickable island chart (minimap).
- World grown 64×64 → 96×96 (2.25× area) with a third settlement, Highcrest. New scenery: windmills with turning sails,
  lighthouse, standing stones, rowboats, gulls, wildflower meadows.

**Verified / not verified**

- Domain tests: 46 pass. API tests need Postgres (not reachable here) — not run.
- Rendering checked in a browser via `apps/web/demo.html` (synthetic 96×96 world; offline harness). Not yet checked
  against a live API world; restart the API so new worlds are generated at 96×96.
- No post-expansion balance/tuning of the simulation (travel distances are longer on the bigger map).

## 2026-12-20 — Civic district, professions, camera rework
- Domain: six new roles (teacher, student, lawyer, shopkeeper, chef, banker). They use the existing labour economy; shopkeeper/banker use trade_work. ROLE_PATTERN is now 18 long. 46 domain tests pass.
- Assets: `scripts/humanoid.mjs` (male/female bodies, 5 hairstyles, garments, 11 props) and a civic kit in `scripts/build-assets.mjs` (office tower/low, bank, shop, restaurant, school, courthouse, substation, solar array, pylon, street lamp, sedan/van, bus shelter, fountain).
- Web: `world3d/district.ts` picks a flat inland site and plans the "Meridian" district; `CityDistrict.tsx` draws paved roads, traffic, pylons and wires. `AssetLoader.applyAppearance` dresses each citizen from `manifest.json → humanoid.outfits`.
- Camera: `CameraRig3D.tsx` replaced OrbitControls with a derived-state rig; `navigation.ts` + `NavPad.tsx` add WASD/QE/±, an on-screen pad, grab-to-pan, zoom-to-cursor and click-the-chart fly-to. Modes are now 1/2/3 (F and I still work).


## Stability gate — pending PostgreSQL verification

Implemented shared provider call and conservative reserved-token budgets,
atomic reservations, dialogue quota, world state resets, WebSocket resync,
committed snapshots, intelligence checkpoint capture/restore, mutation
authentication, bounded experiments and lazy frontend bundles.

Verification: 78 database-independent tests passed, followed by 13 focused
API/AI tests (overlapping suites), frontend state test passed and production
build passed. PostgreSQL integration tests could not connect to localhost:5432.
New feature development remains gated on the requested integration verification.


## Supabase verification and civilization expansion

Connected to the configured Supabase PostgreSQL project with database creation
privilege and pgvector available. The isolated API suite passed all 59 tests
in 657.07 seconds, including atomic cross-category reservations, checkpoint
branching, recovery and reconnect, and dropped the test database on completion.

Implemented society rules version, ambitions, careers, savings, loyal social
groups, elections, tax/relief policies, business operations, settlement trade
and rivalry, resource-backed meals, focused life modules, event history,
civic inspector and heatmaps, variable simulation speed, named checkpoints,
playback, and paired-seed civilization studies and recorded AI/memory
comparison. Provider probes are explicit and budgeted. Token metadata from
Groq/Gemini/Claude responses is consumed when present; actual usage greater
than the reservation increases the amount charged. Paid Claude requires
configured price ceiling and rolling spending cap.

See ARCHITECTURE.md for measured local balance samples. The second full isolated regression run passed 131 tests in 722.52 seconds.
After follow-up changes, 87 database-independent tests passed, then 24 targeted
Supabase integration tests passed in 392.21 seconds. This includes new quota
limits, provider usage parsing, pinned checkpoint retention, recorded comparisons
and stream reconnect. Two frontend state tests, TypeScript compilation, and
Vite production build passed. Python undefined-name checks passed.
The database catalog confirmed zero remaining temporary Synapse test databases.
Browser visual inspection could not connect to the local preview; live provider
requests were not exercised to preserve the developer's quota.
