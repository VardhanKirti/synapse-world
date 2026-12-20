# Synapse World — Roadmap

Source of truth for scope: `docs/ENGINEERING_BLUEPRINT.md` (converted from the
attached `.docx`). This file tracks phases, dependencies, risks and gates.
Update it at the end of every phase; do not let it drift from reality.

## Phases

| Phase | Weeks (guide) | Scope | Depends on | Gate |
|---|---|---|---|---|
| **1. World engine** | 1–3 | Deterministic tick engine: map, citizens, economy, A*, utility policy, interventions, snapshots, CLI runner | none | 10,000-tick randomized run with zero invariant violations; identical seed ⇒ identical hash; p95 tick time measured at 12/50/100/500 citizens |
| **2. Full stack** | 4–6 | FastAPI command/query API, Postgres persistence (events, snapshots, commands), WebSocket stream, React+PixiJS map UI, reconnect handling | Phase 1 | Reload/replay and live UI converge; restart recovers from snapshot with no duplicate transfers |
| **3. AI depth** | 7–9 | Typed decision contract, fake-provider pipeline, Groq/Gemini/Claude adapters, budget ledger + paced scheduler, local embeddings, hybrid memory retrieval, evidence inspector | Phase 2 | Zero invalid actions and zero over-budget attempts in fault-injection tests |
| **4. Experience** | 10–12 | Intervention drawer, scenario presets UI, trust graph (Cytoscape), heatmaps, ECharts dashboards, branching/checkpoints, benchmark harness, baselines A–D, ablations | Phase 3 | First-time user completes a scenario and exports a comparison unaided |
| **5. Release** | 13–14 | OpenTelemetry/Prometheus/Grafana, security hardening, load tests, accessibility pass, static replay deployment, architecture diagrams, README, demo recording | Phase 4 | No unexplained UI states, no secrets, no mandatory paid calls, reproducible offline replay |

Stretch (P3, only after P0–P2 acceptance): local LLM via Ollama, learned
local policy distillation, 100–500 citizen stress mode, advanced diffusion.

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
- **Persistence**: snapshots serialize to/from a Python dict today
  (`serialize.py`); Phase 2 adds the Postgres schema from §11 and the
  outbox/SKIP LOCKED job queue.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Per-citizen planning (`known_tiles`, scouting scan) is O(role-specific work) per citizen per tick; measured 133 ms/tick at 500 citizens vs the 50 ms p95 target at 100 citizens (100 citizens measured at 2.7 ms/tick, well inside target) | Stress mode (P3) would need profiling/spatial indexing before use | Already isolated behind the `Planner`/`PathCache` boundary; defer optimization until Phase 4 benchmarking, per the guide's "profile before optimizing" instruction |
| `.docx` blueprint is the only source of the full spec; any detail pandoc dropped (noted at conversion time: title/header/footer text only, no body content) | Low — only decorative header/footer lines were dropped | Converted copy kept at `docs/ENGINEERING_BLUEPRINT.md` for diffing against the original if questions arise |
| This container builds the repo under `/home/user/sw` and syncs it to the `E:\Synapse World` folder on Vardhan's PC after each session; there is no git remote yet | A desync between this session's work and the Windows copy if both are edited concurrently | Keep the Windows folder as the single working copy going forward once copied; `git init` there so Vardhan can diff/commit locally |
| No Docker/Postgres available in this sandbox | Can't yet smoke-test the Phase 2 Postgres schema here | Phase 2 work will run against Vardhan's machine (Remote Control is off, so this will need either folder-based edits + Vardhan running `docker compose up`, or a decision to enable Remote Control) |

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
