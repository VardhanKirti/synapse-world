AI CIVILIZATION LABORATORY / CAPSTONE BUILD MANUAL

A living, inspectable society where humans change the rules, agents
adapt, and every outcome can be measured and replayed.

## Build contract

Local-first, 2D, 12 citizens initially, one authoritative world engine,
optional cloud reasoning, no mandatory paid infrastructure. Target: a
polished public replay demo and a private live sandbox. All numerical
performance claims in this plan are targets, not achieved results.

## Reading map

01–04 Product, scope, architecture and setup\
05–09 Simulation, agents, memory and inference\
10–13 Budget, persistence, transport and visual experience\
14–17 Interventions, analytics, experiments and reliability\
18–20 Deployment, roadmap and portfolio delivery

## Definition of success

A first-time visitor launches a scenario in one click, changes a
resource or policy, understands why citizens react, compares a control
run, and exports the evidence. A developer can reproduce a run without a
cloud key.

Planning assumptions: a solo developer, 12–16 weeks at 12–18 hours/week;
laptop hardware unspecified. Claude spending is opt-in. Exact Gemini
quota must be entered from the account dashboard.

# 01 Product and user journey

The core experience is an interactive social simulation, not a chatbot.

## First 60 seconds

Landing screen shows a live recorded world with a prominent Start
sandbox button and three presets: Water crisis, Trade boom, and Trust
breakdown. Start defaults to 12 citizens, two settlements and a fixed
seed. No account or API key required for rules-only mode.

## The main loop

Observe the map → select a citizen → inspect needs, goals and evidence →
introduce an intervention → watch outcomes → compare with the original
run. The interface always shows whether time is running, paused or
replaying.

## User personas

Explorer: guided presets and plain-language explanations. Experimenter:
seeds, policy parameters and baseline comparison. Engineer: event
traces, token ledger and benchmark exports. Progressive disclosure keeps
technical controls out of the default view.

## Non-goals

No open-ended web tools, unrestricted agent code execution,
photorealistic 3D, multiplayer editing or real-world predictions.
Synthetic citizens are not validated models of human society.

## Acceptance

Five new users should launch a preset and inject an event without help
within two minutes; record task success and confusion points. Revise
labels and onboarding before adding features.

## Implementation references

[Nielsen Norman usability heuristics \|
https://www.nngroup.com/articles/ten-usability-heuristics/](https://www.nngroup.com/articles/ten-usability-heuristics/)

# 02 Feature scope and priorities

Difficulty: S = small (1–2 sessions), M = medium (several sessions), H =
high (one or more weeks). Estimates assume learning time.

## P0 / playable foundation

S: seeded scenarios, play/pause/speed, citizen inspector, resource
controls. M: grid movement, economy, deterministic tick engine, event
timeline, map renderer, snapshot persistence. H: reliable replay and
live stream recovery.

## P1 / intelligent society

M: utility policies, role-specific actions, trust graph, typed
proposals, provider adapters, quota dashboard. H: event-driven
deliberation, memory retrieval, negotiation protocol, asynchronous
inference and stale-result rejection.

## P2 / research laboratory

M: scenario editor, charts, export, comparative dashboard,
accessibility. H: branch from checkpoint, benchmark harness, ablation
experiments, load testing, fault injection and local policy
distillation.

## P3 / optional stretch

H: local LLM, learned policy, 100–500 citizen stress mode, advanced
social diffusion. Do not add these before P0–P2 acceptance tests pass.
No fine-tuning requirement for the core product.

## Scope gate

Every feature must have a user-visible purpose, a deterministic
fallback, a test and a metric. Drop decorative features that do not
support observation or experimentation.

# 03 System architecture

Use a modular monolith plus a separate inference worker. Avoid premature
microservices.

## Data flow

React/PixiJS → FastAPI command endpoint → durable command queue in
PostgreSQL → single world runner → event log + snapshots → WebSocket
gateway → browser. World runner → decision requests → inference worker →
model gateway → validated proposals → world runner.

## Ownership and concurrency

One writer per world; acquire a PostgreSQL advisory lock on a dedicated
connection. Use transaction boundaries for events and state versions.
API processes never mutate simulation state directly. Async workers
handle network I/O; CPU-heavy experiments use separate processes.

## Boundaries

domain: pure simulation; application: commands and orchestration;
infrastructure: SQL, providers and queues; presentation: API and UI.
Domain imports no FastAPI or model SDK. Provider adapters implement a
shared protocol.

## Failure semantics

At-least-once jobs with idempotent result application. A crash after an
API request can still incur a charge; reserve budget before sending and
treat ambiguous timeouts as spent until reconciled. Never claim
exactly-once external inference.

## Scale path

Start one world runner and one worker. Add independent world partitions
and workers only after measuring contention. PostgreSQL remains durable
source of truth; Valkey is optional for transient fan-out.

## Implementation references

[FastAPI \|
https://fastapi.tiangolo.com/](https://fastapi.tiangolo.com/)

[PostgreSQL locking \|
https://www.postgresql.org/docs/current/explicit-locking.html](https://www.postgresql.org/docs/current/explicit-locking.html)

[Valkey \| https://valkey.io/](https://valkey.io/)

# 04 Repository and setup

Use Python 3.12+, TypeScript, React and PostgreSQL with pgvector. Pin
versions after testing compatibility.

## Repository

apps/web (React UI), apps/api (FastAPI), packages/domain (world rules),
packages/ai (gateway, retrieval), workers (runner, inference),
migrations, scenarios, tests, benchmarks, infra, docs/adr. Use a Python
workspace or editable installs and a frontend lockfile.

## Bootstrap steps

Install Git, Python, Node LTS and Podman or Docker Engine. Create Python
virtual environment; install fastapi, uvicorn, pydantic, sqlalchemy,
asyncpg, alembic, pytest, hypothesis. Scaffold React TypeScript with
Vite; add pixi.js, zustand, @tanstack/react-query, echarts, cytoscape
and Playwright.

## Local services

Compose PostgreSQL with pgvector, API, runner and inference worker.
Store secrets in ignored .env; commit .env.example with empty values.
Add health checks, migration command and seed script. Start frontend
separately during development.

## First vertical slice

Create GET /health, POST /worlds and GET /worlds/{id}; render a static
seeded map and one moving citizen. CI runs lint, type checks and unit
tests. Learn HTTP, JSON, async/await, SQL transactions and React state
before expanding.

## Implementation references

[Vite \| https://vite.dev/guide/](https://vite.dev/guide/)

[SQLAlchemy async \|
https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)

[Alembic \|
https://alembic.sqlalchemy.org/](https://alembic.sqlalchemy.org/)

[Podman \| https://podman.io/](https://podman.io/)

# 05 World engine and economy

Build the world without AI first. A fixed seed and ordered commands must
produce identical state hashes.

## State model

64×64 tile map with terrain, walkability and resource stocks; 12
citizens with location, health, hunger, energy, inventory, role and
goals. Two settlements have storage, prices and policy settings. Use
integer quantities or fixed-point arithmetic for reproducibility.

## Tick order

At 2 ticks/sec wall time (configurable), apply commands sorted by
sequence, regenerate resources, update needs, collect intents, resolve
movement and trade conflicts in stable order, commit events, update
metrics. Render at independent frame rate. Pause freezes world ticks,
not quota clocks.

## Movement and economy

Use A\* over walkable tiles; cache routes by terrain version. Gather
removes stock, consume removes inventory, trade transfers both goods and
credits atomically. Add explicit production, decay and regeneration
events. Price adjusts using bounded supply/demand rules.

## Implementation steps

Write dataclasses and pure step(state, commands, rng). Add resource and
movement tests, then utility actions. Persist snapshots only after
engine tests pass. Use spatial buckets if neighbor checks become
expensive.

## Acceptance

No negative stock, invalid positions or duplicated transfers in 10,000
randomized ticks. Identical seed + commands yields identical canonical
hash. Measure tick p95 with 12, 50, 100 and 500 citizens.

## Implementation references

[Mesa agent-based modeling concepts \|
https://mesa.readthedocs.io/](https://mesa.readthedocs.io/)

[Red Blob Games A\* tutorial \|
https://www.redblobgames.com/pathfinding/a-star/introduction.html](https://www.redblobgames.com/pathfinding/a-star/introduction.html)

[Hypothesis \|
https://hypothesis.readthedocs.io/](https://hypothesis.readthedocs.io/)

# 06 Citizen intelligence and roles

Separate simulated citizens from software services. Citizens are
persistent entities, not independent chat sessions.

## Population allocation

4 gatherers: acquire food/water; 2 builders: repair and improve storage;
2 traders: exchange goods; 2 scouts: discover resource changes; 1
mediator: resolve disputes; 1 steward: propose community policies. Roles
constrain available actions, not personality.

## Local decision layer

Every citizen uses utility scoring: weighted hunger, risk, distance,
trust and role goals. Select the highest legal action; use seeded
tie-breaks. A finite state machine executes travel, gather, rest, trade
and repair. Personality modifies weights, not physical laws.

## Cloud deliberation layer

Trigger only for meaningful novelty: repeated failure, scarcity
threshold crossing, rejected trade, conflicting goals or major policy
change. Cooldown per citizen, priority queue and fair rotation. The
agent receives compact observations and chooses from allowed actions.

## Service roles

Orchestrator ranks candidates; memory service retrieves evidence;
gateway chooses provider; validator checks schema and world legality;
evaluator scores outcomes; narrator renders event templates. Only
deliberator and optional evaluator require LLMs. No recursive
agent-to-agent calls.

## Negotiation protocol

Offer → accept/reject/counter → atomic commit. Limit to two
counteroffers and expire by tick. Local rules handle normal trades; rare
disagreements may request a single LLM proposal. All citizens have
partial observations, not omniscient world access.

## Implementation references

[Utility AI overview \|
https://www.gameaipro.com/](https://www.gameaipro.com/)

[Generative Agents research \|
https://arxiv.org/abs/2304.03442](https://arxiv.org/abs/2304.03442)

# 07 Typed decisions and orchestration

Treat model output as untrusted proposals, never as executable
instructions.

## Decision contract

Request: decision_id, world_id, citizen_id, observed_tick,
state_version, role, needs, allowed_actions, evidence IDs, deadline.
Response: action enum, target_id, bounded quantity, reason_summary (max
160 chars), evidence_ids. No hidden chain-of-thought requested or
stored.

## Pipeline

Detect event → deduplicate by citizen/event fingerprint → rank by
urgency, novelty and waiting time → reserve quota → build prompt →
invoke adapter → validate Pydantic schema → enqueue proposal → recheck
current preconditions → apply or fallback.

## Async design

Use asyncio.Semaphore(2) globally and one in-flight request per provider
initially. Use bounded queues, timeout around 15 seconds, and a deadline
measured in wall time plus state freshness. On pause, proposals wait for
the next tick; on reset, discard by world generation.

## Prompt design

Stable system prefix describes rules; compact JSON supplies only
observations and legal actions. Ask for one JSON object. Use schema mode
when supported; otherwise parse strictly. Invalid output falls back to
local policy, not an unbounded repair loop.

## Acceptance

Inject malformed JSON, illegal quantities, nonexistent targets and stale
state versions. No invalid action reaches the engine. Record reason
summary and evidence as model-provided explanation, not proof of actual
reasoning.

## Implementation references

[Pydantic \| https://docs.pydantic.dev/](https://docs.pydantic.dev/)

[Python asyncio \|
https://docs.python.org/3/library/asyncio.html](https://docs.python.org/3/library/asyncio.html)

[Groq structured outputs \|
https://console.groq.com/docs/structured-outputs](https://console.groq.com/docs/structured-outputs)

# 08 Memory and retrieval

Make memory useful, bounded and inspectable rather than appending every
conversation to a prompt.

## Memory tiers

Working: current needs and last 3 events. Episodic: timestamped observed
events with importance, actor and outcome. Semantic: local summaries of
stable facts, such as trusted partners. Use deterministic templates
first; no paid summarization loop.

## Storage and indexing

Postgres memories(id, world_id, citizen_id, tick, text, importance,
embedding, source_event_id). Local sentence-transformers
all-MiniLM-L6-v2 produces 384-dimensional vectors. Start exact cosine
search; add HNSW only after profiling. Add full-text GIN index for named
entities.

## Retrieval

Filter by world and citizen visibility before ranking. Combine lexical
and semantic rankings with reciprocal rank fusion; add recency and
importance. Select top 3–5 within a token cap. Record retrieved IDs.
Delete or archive low-importance memories after configurable retention.

## Implementation

Generate memories from committed events, batch local embeddings in a
worker, query by current dilemma, construct prompt with evidence IDs.
Cache embeddings by normalized text and model version. Rebuild index
when model changes.

## Evaluation

Create 50 labeled retrieval queries with expected event IDs. Compare
recency-only, lexical, vector and hybrid recall@5 and latency. Test
isolation between worlds and citizens. Measure whether retrieval
improves decision success rather than assuming it does.

## Implementation references

[pgvector \|
https://github.com/pgvector/pgvector](https://github.com/pgvector/pgvector)

[Sentence Transformers \|
https://www.sbert.net/](https://www.sbert.net/)

[Postgres full-text search \|
https://www.postgresql.org/docs/current/textsearch.html](https://www.postgresql.org/docs/current/textsearch.html)

# 09 Provider routing and optimization

Use provider SDKs behind one interface. Keep all model IDs configurable
and verify availability at startup.

## Groq / primary

openai/gpt-oss-20b for routine exceptional decisions; optionally
openai/gpt-oss-120b for difficult negotiation. Low reasoning effort
where supported. Keep output and reasoning allowance bounded. Do not use
both models for every decision.

## Gemini / secondary

Select an available free-tier Flash or Flash-Lite model from AI Studio.
Use for settlement planning, complex context and occasional evaluation.
SDK google-genai. Do not hardcode a model that may be retired.

## Claude / optional premium

Select an available low-cost Claude model for rare audit or complex
policy evaluation. SDK anthropic. Disabled by default until a dollar
budget is explicitly configured. Claude is not assumed to have a
permanent free API tier.

## Optimization

Exact cache key includes model, prompt version, legal actions and
observation fingerprint; revalidate cached proposal. Coalesce duplicate
requests. Use local retrieval, compact JSON and hard token ceilings.
Avoid semantic caching of decisions with materially different state.

## Fallback

On 429 honor retry-after and provider cooldown; on timeout or invalid
output use local policy. A different provider may be used only if it has
an available scheduled slot and budget. Never silently switch to paid
inference.

## Implementation references

[Groq SDK/docs \|
https://console.groq.com/docs/quickstart](https://console.groq.com/docs/quickstart)

[Gemini SDK \|
https://ai.google.dev/gemini-api/docs/quickstart](https://ai.google.dev/gemini-api/docs/quickstart)

[Claude API \|
https://platform.claude.com/docs/en/api/overview](https://platform.claude.com/docs/en/api/overview)

# 10 24-hour inference budget

Published Groq free limits checked 20 Dec 2026: both GPT-OSS models list
100 requests/day and 200K tokens/day each, 10 RPM and 8K TPM. Account
limits can differ. Gemini quota is account-specific.

## Conservative daily schedule

Groq 20B: 72 attempts/day, one slot every 20 minutes, max 700 input +
300 completion/reasoning tokens = 72K. Groq 120B: 12/day, every 2 hours,
max 1,000 + 500 = 18K. Gemini: provisional 12/day, every 2 hours, max
1,200 + 400 = 19.2K. Claude: optional 2/day, every 12 hours, max 1,500 +
500 = 4K.

## Total and allocation

98 attempts/day maximum with Claude enabled; 96 without. Combined
planning ceiling 113,200 tokens/day (109,200 without Claude). Groq
primary: 48 citizen decisions, 16 negotiations, 8 reserve; Groq
secondary: 8 complex cases, 4 reserve; Gemini: 8 policy decisions, 4
evaluation; Claude: 2 audits. Reserves are included, not extra calls.

## Pacing and quota algorithm

Set effective daily cap = min(configured cap, floor(0.8 × verified
request quota), floor(0.8 × verified token quota / max tokens per
attempt)) where applicable. If quota unknown, disable provider until
entered. Issue at most one attempt per evenly spaced slot; skip unused
slots, never accumulate a burst. Offset schedules by 5–10 minutes.
Enforce provider reset windows AND rolling 24-hour cap.

## Accounting

Reserve worst-case tokens and estimated cost atomically before sending;
count retries as attempts. Reconcile actual usage including reasoning
and provider overhead; block if limits are exceeded. Respect shared
organization/project limits. Claude monthly spend cap is
user-configured; no auto-top-up. At 2/day, 30 days = 60 calls; cost =
(90K input × input price + 30K output × output price)/1M, plus any extra
billed tokens.

## Practical consequence

12 citizens get only a handful of cloud decisions per day, not constant
conversation. Fast demo mode uses recorded proposals or local rules. The
live world continues 24/7 only while the host runs; no catch-up calls
after downtime.

## Implementation references

[Groq limits \|
https://console.groq.com/docs/rate-limits](https://console.groq.com/docs/rate-limits)

[Gemini limits \|
https://ai.google.dev/gemini-api/docs/rate-limits](https://ai.google.dev/gemini-api/docs/rate-limits)

[Claude pricing \|
https://platform.claude.com/docs/en/about-claude/pricing](https://platform.claude.com/docs/en/about-claude/pricing)

# 11 Persistence and replay

Persist events and checkpoints so the world can be reconstructed without
repeating paid inference.

## Schema

worlds(id, seed, status, tick, version, config);
citizens(world_id,id,state);
events(world_id,seq,tick,type,payload,version);
snapshots(world_id,tick,last_seq,state,hash);
commands(id,world_id,idempotency_key,status);
decisions(id,world_id,observed_version,status,proposal);
usage_ledger(provider,model,slot,attempt,tokens,cost,status).

## Indexes and transactions

Unique (world_id,seq), unique command idempotency key, indexes on
events(world_id,tick), jobs(status,available_at),
memories(world_id,citizen_id). Commit state, event sequence and command
acknowledgement together. Store snapshots every 100 ticks initially.

## Replay and branching

Load nearest snapshot, apply committed events in sequence, verify hash.
Record random outcomes and model proposals, not just prompts. Branch
copies checkpoint into new world with parent ID and source tick. New
branch has independent RNG and commands; shared global API budget.

## Queue implementation

Use SELECT FOR UPDATE SKIP LOCKED to claim inference jobs; lease expiry
recovers abandoned jobs. Unique decision IDs prevent duplicate
application. Keep outbox/event sequence durable; publish after commit.
Never hold database locks during network calls.

## Acceptance

Kill runner mid-tick, restart and verify no duplicate transfer. Replay a
1,000-tick run and compare hashes. Export versioned JSONL with manifest,
seed, config, event log and model metadata; omit secrets.

## Implementation references

[PostgreSQL transactions \|
https://www.postgresql.org/docs/current/tutorial-transactions.html](https://www.postgresql.org/docs/current/tutorial-transactions.html)

[Event sourcing pattern \|
https://martinfowler.com/eaaDev/EventSourcing.html](https://martinfowler.com/eaaDev/EventSourcing.html)

# 12 API and real-time transport

Use REST for commands and snapshots; WebSocket for ordered state deltas
and event notifications.

## Endpoints

POST /worlds, GET /worlds/{id}, POST /worlds/{id}/commands, GET
/worlds/{id}/events?after=seq, GET /worlds/{id}/citizens/{cid}, POST
/worlds/{id}/branches, GET /worlds/{id}/metrics, GET /budget, WS
/worlds/{id}/stream. Commands return 202 + command ID; status arrives in
stream.

## Stream contract

Initial snapshot contains seq and version. Delta contains seq, tick,
changed entities, events. Client discards duplicates, detects gaps and
requests missing events or a fresh snapshot. Heartbeats detect dead
connections; exponential reconnect with jitter.

## Backpressure

Batch updates at 5–10 Hz max; interpolate citizen motion locally at
render rate. Bounded per-client queue; disconnect slow consumers with
resync instruction instead of unbounded memory. Metrics charts
downsample to 1 point per interval.

## Frontend state

TanStack Query handles server snapshots and REST cache; Zustand stores
selection, viewport and live entity map. Do not rerender React for every
sprite frame. Use Pixi ticker for interpolation; server remains
authoritative.

## Acceptance

Simulate disconnect, duplicate and out-of-order messages; client
converges to server state. Measure event-to-screen p95 on localhost,
target under 250 ms excluding LLM latency.

## Implementation references

[FastAPI WebSockets \|
https://fastapi.tiangolo.com/advanced/websockets/](https://fastapi.tiangolo.com/advanced/websockets/)

[TanStack Query \|
https://tanstack.com/query/latest](https://tanstack.com/query/latest)

[Zustand \|
https://zustand.docs.pmnd.rs/](https://zustand.docs.pmnd.rs/)

# 13 Visual identity and UI system

A restrained cartographic laboratory: readable terrain, crisp
typography, meaningful color and no generic AI chat sidebar.

## Layout

Top bar: scenario name, live/replay status, time controls, budget
indicator. Center: full map with pan/zoom and layer toggles. Right
inspector appears only on selection. Bottom: collapsible event timeline
and scrubber. Separate Lab view for charts and experiments.

## Rendering technology

PixiJS (MIT) for 2D GPU-accelerated map, sprites, particles and heatmap
overlays. Use tile chunks and culling; texture atlas for terrain and
citizens. Cytoscape.js (MIT) for social network graph; Apache ECharts
for analytical charts. Do not use graph nodes as physical terrain.

## Visual language

Warm off-white panels, deep slate text, muted teal water, ochre
resources, red only for danger. Distinct citizen silhouettes and role
icons; use labels/patterns alongside colors. System font or open-source
Inter. No gradients, glass panels or decorative AI illustrations.

## Interaction details

Click citizen to inspect role, needs, current action and recent
evidence. Hover resource tile for stock; click event to focus relevant
actors. Layer menu: resources, movement, trust, scarcity. Provide Reset
view, legend and keyboard shortcuts with visible help.

## Accessibility

Use HTML controls outside canvas; keyboard-select citizens through
searchable list; textual map summary, reduced motion, focus states and
contrast checks. Mobile shows map plus bottom sheet; advanced
experiments optimized for desktop.

## Implementation references

[PixiJS guides \|
https://pixijs.com/8.x/guides](https://pixijs.com/8.x/guides)

[Cytoscape.js \| https://js.cytoscape.org/](https://js.cytoscape.org/)

[ECharts examples \|
https://echarts.apache.org/examples/en/index.html](https://echarts.apache.org/examples/en/index.html)

[WCAG \|
https://www.w3.org/WAI/standards-guidelines/wcag/](https://www.w3.org/WAI/standards-guidelines/wcag/)

# 14 Interventions and scenario design

Users should be able to change the world without learning a
configuration language.

## Presets

Water crisis: reduce regeneration by 60% at tick 100. Trade boom: add a
resource deposit and reduce trade friction. Trust breakdown: introduce a
disputed transaction and track cooperation. Each preset has a
plain-language goal and baseline seed.

## Intervention drawer

Select event type, affected region, severity and duration. Show expected
mechanical change before applying; e.g. water regeneration 10 → 4
units/tick. Preview affected tiles, confirm, then add timeline marker.
Undo creates a branch or compensating command; never silently rewrites
history.

## Scenario editor

Use typed sliders for population, resource density, policy weights and
AI mode. Advanced JSON import/export validated by Pydantic. Reject
invalid ranges and unknown fields. Save preset with schema version.

## Inspector and explanation

Display observed event, local policy score or model reason summary,
selected action, outcome and evidence links. Mark rule-based,
AI-assisted, cached and replayed decisions distinctly. Show why a
request was skipped (cooldown, quota, no novelty).

## Acceptance

A user can reproduce a water crisis, compare with baseline and identify
a specific decision that changed an outcome. Every intervention is
recorded as a command with tick and parameters.

## Implementation references

[React accessibility patterns \|
https://react.dev/learn](https://react.dev/learn)

[Playwright \| https://playwright.dev/](https://playwright.dev/)

# 15 Analytics and graph design

Charts should answer questions, not fill empty dashboard space.

## Map layers

Resource heatmap uses normalized tile stock and a visible scale.
Movement trails show recent paths only. Trust links appear on selected
citizen or filtered faction; avoid drawing all edges on the map. Use
Pixi mesh or sprite overlays; update at lower frequency than animation.

## Relationship network

Cytoscape nodes represent citizens; directed edges carry trust and
recent trade volume. Edge width = volume, color/pattern = trust sign.
Use stable layout positions between updates; filter by threshold and
time. Click node synchronizes with map inspector.

## Lab charts

ECharts time series: food/water stock, average health, inequality
(Gini), cooperation rate and population. Compare baseline and
intervention with same axes. Stacked bar: decisions by source. Scatter:
latency vs token cost. Timeline markers identify policy changes.

## Metric definitions

Cooperation = accepted offers / resolved offers (show N/A for zero
denominator). Gini computed on nonnegative inventory wealth; define
wealth units. Survival = living citizens / initial citizens. AI
acceptance = applied valid proposals / attempted calls. Track failures
separately.

## Acceptance

Chart values reconcile with event aggregates; legends and units always
visible. Tooltips identify tick and scenario. Export CSV of underlying
metrics. Test color contrast and 100-node graph performance.

## Implementation references

[ECharts handbook \|
https://echarts.apache.org/handbook/en/get-started/](https://echarts.apache.org/handbook/en/get-started/)

[Cytoscape layouts \|
https://js.cytoscape.org/#layouts](https://js.cytoscape.org/#layouts)

# 16 Benchmark and experiment design

Build a research harness that can run headlessly, independent of the UI.

## Baselines

A: random legal actions; B: deterministic utility policy; C: hybrid
event-triggered LLM without retrieval; D: hybrid with retrieval and
budget routing. Optional E: learned local policy. Keep same action
space, initial state and scenario parameters.

## Protocol

Use 10 fixed seeds × 3 scenarios × 4 baselines, 1,000 ticks each. Run
A/B locally first. For C/D, preallocate a small fixed number of real
inference slots per run over multiple days; record responses. Replays
test reproducibility, not independent LLM quality. Report live sample
size separately.

## Measures

Outcome: survival, resource stability, cooperation, inequality. AI:
schema validity, legal action rate, evidence recall@5, decision success.
Systems: tick p50/p95, event latency, queue depth, tokens per accepted
decision, API failures and cost. Compare mean and variability across
seeds; do not cherry-pick.

## Ablations

Remove memory, change trigger threshold, disable caching, vary token cap
and compare routing policies. Keep all other variables fixed. Use
deterministic scenario fixtures and versioned prompt templates.

## Artifacts

benchmarks/run.py CLI accepts seed, scenario, policy, ticks and budget.
Save manifest, CSV/JSONL and plots; add report with hardware, commit
hash, model IDs and limitations. Optional bootstrap confidence intervals
for paired differences.

## Implementation references

[pytest \| https://docs.pytest.org/](https://docs.pytest.org/)

[SciPy statistics \|
https://docs.scipy.org/doc/scipy/reference/stats.html](https://docs.scipy.org/doc/scipy/reference/stats.html)

[Locust \| https://docs.locust.io/](https://docs.locust.io/)

# 17 Reliability, security and observability

A live demo must degrade gracefully instead of dying when a provider
refuses a request.

## Telemetry

OpenTelemetry traces link command → tick → decision → provider →
application. Prometheus metrics for tick duration, queue depth, provider
latency, token usage, fallback counts and websocket clients. Grafana
local dashboards; structured JSON logs with world/decision IDs.

## Fault handling

Circuit breaker opens after repeated provider failures; half-open probe
only in an available slot. Retry bounded to one when safe and budgeted;
no retry for invalid credentials. Use local fallback and visible status.
Queue limits reject low-priority decisions first.

## Security

API keys server-only, redact headers and prompts from logs, restrict
CORS, validate all commands, cap world count and input size. Public demo
read-only or rules-only; authenticated owner controls live API mode.
Never expose arbitrary tools or code execution to citizens.

## Test pyramid

Unit: pure rules and budget arithmetic. Property: resource invariants.
Integration: real Postgres, fake providers, restart recovery. Contract:
provider response fixtures. E2E: launch, intervene, inspect, replay.
Load: 10 concurrent viewers and 100 citizens initially.

## Targets

Zero illegal committed actions in test suite; p95 tick under 50 ms at
100 citizens on documented hardware; 30+ FPS map on test laptop; zero
over-budget attempts in fault tests. Targets require measurement before
résumé claims.

## Implementation references

[OpenTelemetry Python \|
https://opentelemetry.io/docs/languages/python/](https://opentelemetry.io/docs/languages/python/)

[Prometheus \| https://prometheus.io/docs/](https://prometheus.io/docs/)

[Grafana \|
https://grafana.com/docs/grafana/latest/](https://grafana.com/docs/grafana/latest/)

# 18 Deployment and cost control

Local execution is the reliable free option. Free hosting is useful for
a portfolio, not guaranteed 24-hour compute.

## Local deployment

Compose services with persistent Postgres volume, health checks and
restart policy. Run on laptop or existing home machine; sleep/offline
pauses the world. On restart restore checkpoint and current quota
window, never backfill missed inference slots.

## Public portfolio

Build static React site on GitHub Pages or Cloudflare Pages free tier
subject to current terms. Include a recorded scenario JSONL and browser
replay engine. Offer a rules-only interactive mode via a small
TypeScript port or Web Worker; validate parity against Python fixtures.
No public cloud keys.

## Live remote option

If a free host supports persistent workers, WebSockets and database
limits, deploy private live sandbox there; verify sleep policies first.
Otherwise use local live demo plus public replay. Continuous cloud
hosting may require payment.

## Cost categories

Open-source runtime and local database: no license fee. Electricity,
hardware and internet are not free. Groq/Gemini free quota conditional;
Claude paid usage optional. Set app-level monthly cap and provider
billing limits where supported. Default to zero paid spend.

## Release checklist

Document install, migrations, scenario seed, API quota setup,
backup/restore, demo credentials and limitations. Pin dependencies, run
license scan, keep API keys out of git and rotate leaked keys.

## Implementation references

[GitHub Pages \|
https://docs.github.com/en/pages](https://docs.github.com/en/pages)

[Cloudflare Pages \|
https://developers.cloudflare.com/pages/](https://developers.cloudflare.com/pages/)

[Ollama optional local inference \|
https://ollama.com/](https://ollama.com/)

# 19 Step-by-step delivery roadmap

Suggested 14-week sequence. Each milestone must be demonstrable before
moving forward.

## Weeks 1–3 / foundation

W1: repo, Python/TS fundamentals, schema and CI. W2: seeded world,
movement, needs, economy, invariant tests. W3: Pixi map, controls and
inspector. Gate: playable offline world with 12 citizens.

## Weeks 4–6 / full stack

W4: Postgres events and snapshots. W5: REST/WS, reconnect, frontend
state. W6: role policies, trade and trust. Gate: reload/replay and live
UI converge.

## Weeks 7–9 / AI depth

W7: typed proposal pipeline and fake provider. W8: Groq/Gemini adapters,
quota ledger, paced scheduler, Claude opt-in. W9: local embeddings,
hybrid retrieval and evidence inspector. Gate: no invalid actions or
budget breaches in fault tests.

## Weeks 10–12 / experience

W10: interventions, presets and onboarding. W11: graph, heatmaps, charts
and branching. W12: benchmark harness, baseline and ablations. Gate:
first-time user completes scenario and exports comparison.

## Weeks 13–14 / release

W13: observability, security, load tests, accessibility and performance
tuning. W14: static replay deployment, architecture diagrams, README,
demo recording and measured results. Stretch to 16 weeks if local policy
learning is attempted.

## Daily learning routine

Read official guide, implement one vertical slice, write tests, record
an architecture decision, profile or inspect logs, commit. Do not learn
every framework in isolation before building.

# 20 Advanced AI and portfolio evidence

Fine-tuning is optional; advanced orchestration, retrieval and
controlled evaluation already provide substantive AI depth.

## Local policy distillation / stretch

Collect validated observation-action pairs from rule and LLM policies
with outcomes. Split by scenario/seed to prevent leakage. Train a small
scikit-learn classifier or PyTorch MLP to predict legal action; mask
illegal actions. Compare accuracy, outcome and latency against utility
baseline. This is policy learning, not LLM fine-tuning.

## Optional LLM fine-tuning

Only if hardware permits and enough licensed examples exist: use a small
open-weight model with PEFT/LoRA, local training and held-out
evaluation. Verify model license and provider terms before using
generated outputs for training. Do not make this a release blocker.

## Interview preparation

Explain deterministic vs stochastic simulation, utility AI vs LLM, event
sourcing vs CRUD, idempotency, async vs parallelism, backpressure, HNSW
vs exact search, RRF, token buckets, cache invalidation and why a
modular monolith was chosen.

## Portfolio deliverables

Public demo, 2-minute walkthrough, architecture diagram, ADRs, test
report, benchmark report, reproducible fixtures and documented quota
assumptions. Résumé bullets use measured values only: e.g. implemented
hybrid agent orchestration with X% fewer calls vs baseline at Y outcome
score.

## Final gate

No unexplained UI states, no secrets, no mandatory paid calls,
reproducible offline replay, measured baselines and clear limitations.
The project demonstrates engineering skill; it cannot guarantee hiring.

## Implementation references

[scikit-learn \|
https://scikit-learn.org/stable/](https://scikit-learn.org/stable/)

[PyTorch \|
https://pytorch.org/tutorials/](https://pytorch.org/tutorials/)

[PEFT \|
https://huggingface.co/docs/peft/](https://huggingface.co/docs/peft/)
