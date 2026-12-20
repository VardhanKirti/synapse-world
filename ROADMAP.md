# Synapse World — Roadmap

Source of truth for scope: `docs/ENGINEERING_BLUEPRINT.md` (converted from the
attached `.docx`). This file tracks phases, dependencies, risks and gates.
Update it at the end of every phase; do not let it drift from reality.

## Phases

| Phase | Weeks (guide) | Scope | Depends on | Gate |
|---|---|---|---|---|
| **1. World engine** ✅ | 1–3 | Deterministic tick engine: map, citizens, economy, A*, utility policy, interventions, snapshots, CLI runner | none | 10,000-tick randomized run with zero invariant violations; identical seed ⇒ identical hash; p95 tick time measured at 12/50/100/500 citizens |
| **2. Full stack** ✅ | 4–6 | FastAPI command/query API, Postgres persistence (events, snapshots, commands), WebSocket stream, React+PixiJS map UI, reconnect handling | Phase 1 | Reload/replay and live UI converge; restart recovers from snapshot with no duplicate transfers |
| **3. AI depth** 🟡 | 7–9 | Typed decision contract, fake-provider pipeline, Groq/Gemini/Claude adapters, budget ledger + paced scheduler, local embeddings, hybrid memory retrieval, evidence inspector | Phase 2 | Zero invalid actions and zero over-budget attempts in fault-injection tests |
| **4. Experience** 🟡 | 10–12 | Intervention drawer, scenario presets UI, trust graph (Cytoscape), heatmaps, ECharts dashboards, branching/checkpoints, benchmark harness, baselines A–D, ablations | Phase 3 | First-time user completes a scenario and exports a comparison unaided |
| **5. Release** | 13–14 | OpenTelemetry/Prometheus/Grafana, security hardening, load tests, accessibility pass, static replay deployment, architecture diagrams, README, demo recording | Phase 4 | No unexplained UI states, no secrets, no mandatory paid calls, reproducible offline replay |

Stretch (P3, only after P0–P2 acceptance): local LLM via Ollama, learned
local policy distillation, 100–500 citizen stress mode, advanced diffusion.

## Automatic data retention (2026-12-20, pulled forward from Phase 5's storage concerns)

Vardhan's hosted Supabase Postgres is a free-tier project with a storage
cap, and a long-running world accumulates events/snapshots/memories
indefinitely — so this was built now rather than deferred to Phase 5.

- `apps/api/synapse_api/retention.py`: `prune_world()` deletes rows past
  configurable, **tick-scoped** (not wall-clock) retention windows,
  called once every time a snapshot is taken (`WorldRunner._tick_once`,
  same transaction as the snapshot — not a separate schedule to reason
  about). New settings (all optional, see `.env.example`):
  `SNAPSHOT_RETENTION_COUNT` (default 3), `EVENT_RETENTION_TICKS` (500),
  `NOTABLE_EVENT_RETENTION_TICKS` (5000), `MEMORY_RETENTION_TICKS`
  (3000), `MEMORY_IMPORTANCE_FLOOR` (400).
- What's kept vs pruned:
  - **Snapshots**: only the newest `SNAPSHOT_RETENTION_COUNT` per world.
    Safe because `WorldRunner.start()` only ever loads the single
    *latest* snapshot on restart (see `runner.py`'s `_catch_up`) — this
    setting is a safety margin, not a correctness requirement.
  - **Commands**: only already-*applied*/rejected ones (a still-queued
    command has no `tick` yet and is never touched) older than the
    oldest snapshot still kept — exactly the cutoff catch-up can never
    need to replay past.
  - **Events**: two tiers. Routine per-tick noise (gather/move/ate/plan_
    started/...) past `EVENT_RETENTION_TICKS`; "civilization impact"
    events (`citizen_died`, `plan_failed`, every trade-negotiation stage,
    `directive_issued`, `command_applied`/`rejected` — same set as
    `apps/web`'s own event-feed filter) get the much longer
    `NOTABLE_EVENT_RETENTION_TICKS` instead of being deleted immediately.
    Events are pure history/audit (`GET /worlds/{id}/events`) — never
    read by crash recovery — so this only bounds how far back that
    endpoint can see, never correctness.
  - **Memories**: guide §08's own instruction ("delete or archive
    low-importance memories after configurable retention"), now actually
    implemented — episodic memories past `MEMORY_RETENTION_TICKS` **and**
    below `MEMORY_IMPORTANCE_FLOOR` are pruned; a `citizen_died` memory
    (importance 1000) effectively never qualifies. Semantic facts
    ("trusted partner") are never pruned by this job — there are only a
    handful per citizen and they're meant as standing knowledge.
- 6 new tests: each table's pruning logic in isolation, idempotency (a
  second pass with nothing new to prune deletes 0 rows), and — the
  guide's actual acceptance bar — an end-to-end test that runs a world
  with deliberately tiny retention windows so pruning *genuinely fires
  several times*, then kills and restarts the runner and confirms it
  resumes correctly, proving pruning never breaks the restart/replay
  guarantee from Phase 2. 99/99 total, zero regressions.
- Known limitation, flagged rather than hidden: this forecloses a
  "branch from an arbitrary historical checkpoint" feature, since old
  snapshots won't exist to branch from — that feature isn't built yet
  (still listed under Phase 4's untouched UI pieces), so nothing is
  actually lost today, but it's a real constraint on that future work.

## Phase 4 (started early) — benchmark harness (2026-12-20)

Pulled one Phase 4 deliverable forward since it's backend-only and directly
useful for evaluating Phase 3's negotiation/AI work honestly, without
waiting on the UI:

- [x] `benchmarks/run.py`: headless CLI (`--scenario --seed --ticks --policy
      --sample-every --out-dir`), independent of the API/UI — runs the
      domain engine directly. Baselines implemented: **A** (`RandomPolicy`
      — tries legal actions in seeded-random order, same interface as the
      real planner) and **B** (`utility`, the existing `Planner`). Writes
      `manifest.json` (seed, scenario, policy, commit hash, hardware, final
      metrics, event counts, cooperation rate, and an explicit
      `limitations` list), `metrics.csv`/`metrics.jsonl` (one row per
      sample), and a `summary.png` plot (survival/health/gini over time).
- [x] `RandomPolicy` added to `synapse_domain.policy`, and `Engine` now
      accepts a `policy_factory` so the engine mechanics don't change
      between baselines — only the decision logic does, for a fair
      structural comparison. Tagged `DecisionRecord.source == "random"` so
      it's distinguishable from the rule-based policy in events/snapshots.
- [x] A real run (seed 1, baseline scenario, 300 ticks) shows a genuine,
      unprompted difference between baselines: utility policy averaged
      100% citizen health vs. random's 92.17% — a real signal, not a
      cherry-picked or invented number.
- [x] 3 new tests (manifest/metrics shape, N/A cooperation rate with zero
      resolved trades, determinism) — 78/78 total.
- [x] Evidence inspector (guide §07, previously a named gap): `DecisionRecord`
      now carries `reason` (the AI provider's own `reason_summary`, only
      populated when `source == "ai"`), serialized through snapshots.
      `apps/web`'s citizen Inspector panel shows it when a citizen's last
      decision came from AI. `tsc -b`/`vite build`/`oxlint` all clean — not
      yet visually confirmed in a browser (same caveat as every frontend
      change; needs Vardhan's machine, and in practice needs a real AI
      directive to actually fire to see it populated).
- [x] `benchmarks/sweep.py`: multi-seed/scenario/policy sweep runner built on
      top of `run.py` — runs every `(seed, scenario, policy)` combination,
      aggregates `survival_pct`/`avg_health_pct`/`gini`/`avg_integrity_pct`
      (mean + std, per the guide's protocol) across seeds for each
      `(scenario, policy)` pair, and writes `sweep_report.json`/`.csv`
      alongside each individual run's own output directory. A real local
      sweep (seeds 1-2, baseline scenario, random vs. utility, 100 ticks)
      produced genuine aggregated numbers (e.g. utility's gini mean 0.1887,
      std 0.026 across the 2 seeds) — not fabricated. 2 new tests
      (aggregation shape, JSON/CSV consistency) — 80/80 total. This is
      still only baselines A/B (random/utility); it inherits the same C/D
      limitation as `run.py` above.

### What's verified vs. not, plainly

- Baselines **C** ("hybrid event-triggered LLM without retrieval") and
  **D** ("hybrid with retrieval and budget routing") per the guide's §16
  protocol are **not implemented in this script** — they need the live
  `apps/api` orchestrator, a real Postgres, and real provider keys/network,
  none of which a standalone CLI run from this sandbox can exercise
  meaningfully. Calling `--policy` with anything other than `random`/
  `utility` fails fast with a clear message rather than silently
  substituting something else.
- `cooperation_rate` is correctly `null` (not `0`) in every run so far,
  because no citizen behavior autonomously proposes trades yet (see Phase
  3's negotiation-protocol gap) — "show N/A for zero denominator" per the
  guide's metric definitions, not glossed over as zero cooperation.
- The guide's full protocol (10 seeds × 3 scenarios × 4 baselines × 1,000
  ticks, ablations) has not been run — this is the harness, not yet the
  actual benchmark report.

## Phase 3 — in progress (2026-12-20, same day as Phases 1–2): typed decisions, budget, fake-provider pipeline done

- [x] `synapse_domain`: `Directive` — a validated, one-shot AI proposal queued
      on a `Citizen`. The `ai_directive` command validates it (citizen
      alive, action is a legal enum value, quantity/resource/reason-length
      bounds) exactly like every other command; `Planner._realize_directive`
      rechecks it is *still* legal immediately before acting on it and
      clears it whether or not it could be realized (never retried, never
      silently stale). This is the only path by which AI output can affect
      the world — model output never reaches the engine directly.
- [x] `apps/api/synapse_api/ai/contract.py`: typed `DecisionRequest`/
      `DecisionResponse` (guide §07) — bounded quantity, 160-char reason
      summary, schema + legality validation (`parse_response` rejects
      malformed JSON or an action outside what was actually offered).
- [x] `apps/api/synapse_api/ai/budget.py`: `usage_ledger` Postgres table +
      `BudgetLedger` — reserve-before-send accounting, per-provider evenly
      spaced slot pacing (a missed slot is never recovered as a burst), and
      a rolling 24-hour attempt cap, independent of process restarts
      (guide §10's conservative daily schedule: Groq 72+12, Gemini 12,
      Claude 2 attempts/day).
- [x] `apps/api/synapse_api/ai/providers/`: `FakeProvider` (deterministic,
      no network, used in tests) plus `GroqProvider`/`GeminiProvider`/
      `ClaudeProvider` written to each provider's published API shape.
- [x] `apps/api/synapse_api/ai/gateway.py`: `AIGateway` — routes each
      decision category to a primary provider with an ordered fallback list
      (never silently substitutes paid inference for a free-tier category);
      `asyncio.Semaphore(2)` global + one lock per provider (guide §07
      "Async design").
- [x] `apps/api/synapse_api/ai/orchestrator.py`: trigger detection +
      non-blocking dispatch, wired into `WorldRunner`. Triggers are
      evaluated synchronously each tick (cheap, no I/O); a triggered
      citizen's request runs as a background `asyncio.Task`, so tick
      cadence is **never** affected by provider latency — "on pause,
      proposals wait for the next tick" holds structurally, not by luck.
      Per-citizen cooldown prevents re-triggering while a request is still
      in flight or just resolved.
- [x] `GET /budget` now reports real `usage_ledger` data (attempts today,
      daily cap, enabled) instead of the Phase 2 stub.
- [x] 15 new tests (contract validation, budget pacing/cap enforcement
      against a real Postgres, gateway routing/fallback, orchestrator
      trigger/cooldown/dispatch end-to-end with `FakeProvider`) — 60/60
      total passing, including all of Phase 1/2's existing suite unchanged.
- [x] `apps/api/synapse_api/memory/`: episodic memory tier (guide §08) —
      `memories` Postgres table (pgvector `embedding` column + full-text GIN
      index), deterministic event→text templates (no paid summarization),
      `LocalEmbedder` (sentence-transformers, lazy-loaded) with graceful
      degradation to lexical-only search if it can't load, and hybrid
      retrieval (lexical `ts_rank` + semantic cosine distance combined by
      reciprocal rank fusion, filtered to one world/citizen first). Wired
      into both the tick loop (memories generated every tick from the
      events that were just persisted) and the orchestrator (retrieved
      memories become a citizen's `evidence`/`evidence_ids` in its next
      `DecisionRequest`, so a provider actually sees relevant past context,
      not just current needs). 6 more tests (generation, embedding,
      retrieval ranking, fallback, citizen-scoping) — 66/66 total.
- [x] `synapse_domain`: negotiation protocol (guide §06) — `Offer`
      (from/to citizen, give/want resource+quantity, counter count, expiry
      tick), `propose_trade` and `respond_trade` commands. Accept is
      atomic (barter happens or it doesn't, never partial) and rechecks
      both citizens' inventories at accept time, not just proposal time
      (same "recheck current preconditions" pattern as `ai_directive`);
      counter is capped at two rounds and flips proposer/recipient; offers
      expire by tick. 7 new tests — 73/73 total.

### What's verified vs. not, plainly

- Everything above was tested against a **real** Postgres (this sandbox's
  own dockerized `pgvector/pgvector:pg16`, same as Phase 2) with the fake
  provider exercising the full pipeline: trigger → reserve budget → invoke
  → validate → enqueue `ai_directive` command → consumed by the next tick's
  decision, with the engine rechecking legality independently.
- The real Groq/Gemini/Claude adapters are written to each provider's
  documented REST API shape (structured/schema JSON output, correct
  endpoints and auth headers) but are **unverified against a live
  account** — this sandbox's network allowlist does not include
  `api.groq.com`, `generativelanguage.googleapis.com` or
  `api.anthropic.com`. Vardhan has added his Groq and Gemini keys to the
  repo-root `.env`; the next real test of these has to happen from his
  machine (or any environment with real egress), not from here. Named
  risk, not papered over — see Risks table below.
- Only two of the guide's five "meaningful novelty" trigger kinds are
  implemented: repeated failure (`Citizen.failures`) and a scarcity
  threshold crossing (hunger/thirst ≥ 700/1000). "Rejected trade",
  "conflicting goals" and "major policy change" have no existing domain
  signal to key off yet and are left for a later pass rather than faked.
- Claude dollar-cost accounting is a placeholder `0.0` until the real
  adapter is exercised and returns actual token/cost usage from the
  Anthropic API — tracked honestly as a gap in `usage_ledger`'s
  `estimated_cost_usd`/`actual_cost_usd` columns, not invented.
- `LocalEmbedder` is likewise **unverified live**: downloading the
  `all-MiniLM-L6-v2` weights needs huggingface.co, which this sandbox's
  network allowlist also excludes. The retrieval SQL/ranking logic itself
  is tested against a real Postgres with a test-only deterministic
  embedder (`HashEmbedder`, feature hashing — never a production path);
  whether it can actually load the real model has to be checked from
  Vardhan's machine or any environment with real egress.
- Only 6 event kinds generate memories (`citizen_died`, `plan_failed`,
  `sold`, `bought`, `repaired`, `directive_issued`) — a deliberate choice to
  keep the table and retrieval signal-to-noise reasonable rather than
  recording every gather/eat/drink/move. Easy to extend; documented rather
  than silently narrow.
- The guide's §08 "Evaluation" deliverable (50 labeled retrieval queries,
  recall@5 comparison across recency/lexical/vector/hybrid) is not built —
  real future work, not faked with invented numbers.

### Mediator/steward negotiation behaviour (2026-12-20, closes the gap below)

- `Planner.negotiation_candidate(c)`: a mediator/steward with a staple
  (food/water) they can spare — holds at least 3 and isn't themselves
  close to needing it — scans their own settlement (deterministic id
  order) for the first settlement-mate who has none of that staple and is
  genuinely short on it, and proposes giving 2 units for 1 wood in return
  (or, if the recipient holds no wood, 1 unit of whichever other staple
  they can spare back). `Planner.offer_response(c)`: pure accept/reject
  logic for *any* citizen holding a pending incoming offer — accepts only
  if they actually need what's offered and can truly spare what's asked.
  `Engine._act` wires both in: a citizen with a pending offer answers it
  (via the existing `respond_trade` command) before doing anything else
  that tick; a mediator/steward with no current plan tries
  `negotiation_candidate` and, on a successful `propose_trade`, spends the
  tick on that instead of generic labour. Both commands are applied
  through the same `apply_command`/`HANDLERS` path as any other command
  (origin `"citizen"`), so every precondition recheck and the
  counteroffer cap already tested in `test_negotiation.py` still applies —
  nothing new was added to the trust boundary.
- 8 new tests (`test_mediator_behavior.py`): candidate construction (wood
  ask, staple-for-staple fallback, no-candidate cases) and an end-to-end
  multi-tick run showing a real settlement-mate receiving and using food
  it didn't start with. 88/88 total, zero regressions (10k-tick invariant
  check included).
- Deliberately still simple, flagged rather than hidden: only mediators/
  stewards initiate (regular citizens only ever respond), only food/water
  are offered (never wood-for-wood or multi-resource bundles), there's no
  cooldown between proposals beyond "my last offer already landed
  somewhere" (a mediator with nothing else to do will try again next
  tick), and counter-offers from the recipient's side are never attempted
  by this logic (though the mechanic supports it, tested separately in
  `test_negotiation.py`) — recipients only ever accept or reject.

### Phase 4 continued: events feed + intervention drawer (2026-12-20)

- `apps/web`'s delta messages already carried per-tick `events` over the
  WebSocket (guide §12), but the frontend silently dropped them. Fixed:
  `store.ts` now keeps a capped (100-entry) rolling event log,
  `useWorldStream` appends each delta's events to it.
- New "Recent events" panel in the Inspector sidebar: filters down to the
  kinds worth a person's attention (`citizen_died`, `plan_failed`,
  `trade_offered`/`accepted`/`rejected`/`countered`, `command_applied`/
  `rejected`) rather than every per-tick event, with a human-readable
  one-line description per kind. This is also how the new mediator/
  steward trades (above) become visible without needing the trust-graph
  UI yet.
- New "Interventions" drawer in the same sidebar: a form over the
  already-existing `POST /worlds/{id}/commands` endpoint — no new backend
  surface — covering `adjust_storage`, `set_regeneration`, and
  `set_trade_friction` (the three scenario commands that take simple
  scalar params; `spawn_deposit` and `set_policy` need more structure and
  are left for a follow-up pass rather than built with placeholder
  inputs). Shows the command's accepted/rejected status after submit.
- `tsc -b`, `vite build`, and `oxlint` all clean. **Not yet visually
  verified in a real browser** — same caveat as every frontend change
  this session; needs Vardhan to actually look at it and confirm events
  show up and a submitted command takes effect.
- Still missing from the guide's full Phase 4 UI scope: trust graph
  (Cytoscape), ECharts dashboards, branching/checkpoints, scenario
  presets UI.

### Semantic memory tier (2026-12-20)

- Guide §08: "Semantic: local summaries of stable facts, such as trusted
  partners... deterministic templates first; no paid summarization loop."
  `apps/api/synapse_api/memory/store.py`'s `generate_semantic_facts()`:
  every `trade_accepted` event bumps a persisted per-ordered-pair
  `trust_counters` row (new migration `ccbc59f8d53d`); once a pair crosses
  `TRUST_THRESHOLD` (2), it upserts *one* standing fact per citizen
  ("citizen N has become a trusted trade partner (K successful trades)")
  rather than adding a new row every trade — `memories` gained `kind`
  (`"episodic"`/`"semantic"`) and `subject_id` columns so a fact can be
  found again and updated in place. Wired into `WorldRunner._tick_once`
  right after episodic generation. Semantic facts flow through the same
  `retrieve()`/embedding pipeline as episodic memories with no extra code.
- 5 new tests (below-threshold no-op, fact creation for both citizens,
  repeated trades update the same row rather than multiplying, two
  different partners tracked independently, non-trade events ignored).
  93/93 total, zero regressions.
- Deliberately minimal: only trades currently feed the trust counter (no
  other kind of "this citizen helped me" signal yet), and the fact's
  wording is a single fixed template, not a richer graded description.

### Known gaps carried forward in Phase 3

- Evidence inspector UI (surfacing `reason_summary`/`evidence_ids` per
  citizen): done — see "Evidence inspector" under Phase 4 below
  (`DecisionRecord.reason`, shown in the Inspector panel).
- Quota pacing uses the guide's published conservative numbers directly
  rather than deriving them from a live "verified request/token quota"
  call to each provider (guide §10's `min(configured cap, 0.8 × verified
  quota, ...)` formula) — reasonable since no provider has been called yet
  to verify anything against, but worth revisiting once real traffic exists.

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
- **Mediator/steward behaviours**: now broker simple staple-for-wood (or
  staple-for-staple) trades autonomously — see "Mediator/steward
  negotiation behaviour" above. Dispute resolution and community policy
  proposals are still unbuilt and depend on the negotiation protocol.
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
| The frontend was never rendered in an actual browser (no browser reachable from this container) | A visual bug (e.g. coordinate math, color, layout) could exist despite clean `tsc`/lint | **Resolved**: Vardhan ran `npm run dev` on his own machine and confirmed the map renders with moving citizen dots |
| Real Groq/Gemini/Claude adapters (Phase 3) are unverified against a live account — this sandbox's network allowlist excludes their API hosts | A live key could surface a request-shape bug (wrong field name, auth header, response parsing) that the fake-provider tests can't catch | Keep `FakeProvider` as the default in tests; test the real adapters once from an environment with real egress and a real key (Vardhan's machine, once his API/Gemini keys are confirmed working) before relying on them for a live demo |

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
