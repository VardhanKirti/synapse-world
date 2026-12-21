"""REST + WebSocket endpoints (guide §12 "Endpoints")."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from synapse_domain import PRESETS
from synapse_domain.metrics import sample
from synapse_domain.serialize import from_dict

from . import repo
from .schemas import (
    BudgetOut,
    BudgetProviderStatus,
    CitizenOut,
    CommandAccepted,
    CreateWorldRequest,
    EventOut,
    MetricsOut,
    SubmitCommandRequest,
    WorldSummary,
)

router = APIRouter()


def _world_summary(world) -> WorldSummary:  # noqa: ANN001
    return WorldSummary(
        id=world.id, scenario_id=world.scenario_id, seed=world.seed, status=world.status,
        tick=world.tick, version=world.version, created_at=world.created_at,
        speed=world.config.get("speed", 1), ai_mode=world.config.get("ai_mode", "hybrid"),
        memory_enabled=world.config.get("memory_enabled", True),
    )


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/scenarios")
async def list_scenarios() -> dict:
    return {sid: cfg.to_dict() for sid, cfg in PRESETS.items()}


@router.post("/worlds", response_model=WorldSummary, status_code=201)
async def create_world(body: CreateWorldRequest, request: Request) -> WorldSummary:
    if body.scenario_id not in PRESETS:
        raise HTTPException(422, f"unknown scenario_id {body.scenario_id!r}; see GET /scenarios")
    sessionmaker = request.app.state.sessionmaker
    try:
        async with sessionmaker() as session:
            world = await repo.create_world(session, body.scenario_id, body.seed, body.population, body.ai_mode, body.memory_enabled)
    except OperationalError as exc:
        raise HTTPException(503, "Database unavailable. Start PostgreSQL and apply the migrations.") from exc
    await request.app.state.runners.ensure_running(world.id)
    return _world_summary(world)


@router.get("/worlds/{world_id}", response_model=WorldSummary)
async def get_world(world_id: uuid.UUID, request: Request) -> WorldSummary:
    async with request.app.state.sessionmaker() as session:
        world = await repo.get_world(session, world_id)
    if world is None:
        raise HTTPException(404, "world not found")
    return _world_summary(world)


@router.post("/worlds/{world_id}/commands", response_model=CommandAccepted, status_code=202)
async def submit_command(world_id: uuid.UUID, body: SubmitCommandRequest, request: Request) -> CommandAccepted:
    async with request.app.state.sessionmaker() as session:
        world = await repo.get_world(session, world_id)
        if world is None:
            raise HTTPException(404, "world not found")
        row, created = await repo.enqueue_command(session, world_id, body.kind, body.params, body.idempotency_key)
    return CommandAccepted(command_id=row.id, status="queued" if created else "duplicate")


@router.get("/worlds/{world_id}/events", response_model=list[EventOut])
async def get_events(world_id: uuid.UUID, request: Request, after: int = 0, limit: int = 500) -> list[EventOut]:
    async with request.app.state.sessionmaker() as session:
        rows = await repo.get_events_after(session, world_id, after, limit)
    return [EventOut(seq=r.seq, tick=r.tick, kind=r.kind, payload=r.payload) for r in rows]


@router.get("/worlds/{world_id}/citizens/{citizen_id}", response_model=CitizenOut)
async def get_citizen(world_id: uuid.UUID, citizen_id: int, request: Request) -> CitizenOut:
    async with request.app.state.sessionmaker() as session:
        row = await repo.get_citizen(session, world_id, citizen_id)
    if row is None:
        raise HTTPException(404, "citizen not found")
    return CitizenOut(id=row.id, tick=row.tick, state=row.state)


@router.get("/worlds/{world_id}/metrics", response_model=MetricsOut)
async def get_metrics(world_id: uuid.UUID, request: Request) -> MetricsOut:
    runner = request.app.state.runners.get(world_id)
    if runner is not None and runner.engine is not None:
        return MetricsOut(**sample(runner.engine.state).to_dict())
    async with request.app.state.sessionmaker() as session:
        snap = await repo.latest_snapshot(session, world_id)
    if snap is None:
        raise HTTPException(404, "world not found")
    return MetricsOut(**sample(from_dict(snap.state)).to_dict())


@router.get("/budget", response_model=BudgetOut)
async def get_budget(request: Request) -> BudgetOut:
    """Real provider accounting (guide §10), backed by the ``usage_ledger``
    table: rolling 24h attempt counts per provider and whether each is
    currently enabled (API key present, and for Claude a monthly cap set)."""
    from .ai.budget import BudgetLedger

    async with request.app.state.sessionmaker() as session:
        ledger = BudgetLedger(session)
        rows = await ledger.status()
    return BudgetOut(providers=[BudgetProviderStatus(**row) for row in rows])


@router.get("/worlds/{world_id}/chat-status")
async def chat_status(world_id: uuid.UUID, request: Request) -> dict:
    """Whether civilian conversations are being written by a model or by the local fallback."""
    runner = request.app.state.runners.get(world_id)
    if runner is None:
        return {"enabled": False, "reason": "world is not running"}
    return {**runner.dialogue.status, "decisions": runner.decisions.status}


@router.websocket("/worlds/{world_id}/stream")
async def stream(websocket: WebSocket, world_id: uuid.UUID) -> None:
    await websocket.accept()
    sessionmaker = websocket.app.state.sessionmaker
    runners = websocket.app.state.runners
    runner = runners.get(world_id)
    async with sessionmaker() as session:
        world = await repo.get_world(session, world_id)
    if world is None:
        await websocket.close(code=4404, reason="world not found")
        return

    if world.status == "running" and (runner is None or not runner.running):
        try:
            runner = await runners.ensure_running(world_id)
        except RuntimeError:
            await websocket.close(code=1013, reason="world is recovering")
            return

    queue = await websocket.app.state.manager.connect(world_id)
    try:
        state = runner.committed_snapshot if runner else None
        if state is None:
            async with sessionmaker() as session:
                snap = await repo.latest_snapshot(session, world_id)
            if snap is None:
                await websocket.close(code=4404, reason="world not found")
                return
            state = snap.state
        tick = state["tick"]
        await websocket.send_json(
            {"type": "snapshot", "tick": tick, "seq": state["next_seq"] - 1, "version": state["version"], "state": state}
        )
        await websocket.app.state.manager.pump(websocket, queue, after_tick=tick)
    except WebSocketDisconnect:
        pass
    finally:
        websocket.app.state.manager.disconnect(world_id, queue)

@router.get("/worlds/{world_id}/history")
async def history(world_id: uuid.UUID, request: Request, citizen_id: int | None = None,
                  settlement_id: int | None = None) -> list[dict]:
    from sqlalchemy import or_, select
    from .models import Event
    stmt = select(Event).where(Event.world_id == world_id)
    if citizen_id is not None:
        keys = ("citizen_id", "from_id", "to_id", "victim", "suspect", "officer", "helper", "killed_by")
        stmt = stmt.where(or_(*(Event.payload[key].as_integer() == citizen_id for key in keys)))
    if settlement_id is not None:
        stmt = stmt.where(or_(Event.payload["settlement_id"].as_integer() == settlement_id,
                              Event.payload["partner_id"].as_integer() == settlement_id))
    async with request.app.state.sessionmaker() as session:
        rows = (await session.scalars(stmt.order_by(Event.seq.desc()).limit(100))).all()
    return [{"seq": row.seq, "tick": row.tick, "kind": row.kind, "payload": row.payload} for row in rows]


@router.get("/worlds/{world_id}/research")
async def research(world_id: uuid.UUID, request: Request) -> dict:
    from sqlalchemy import select
    from .models import Memory, TrustCounter
    async with request.app.state.sessionmaker() as session:
        memories = (await session.execute(select(Memory).where(Memory.world_id == world_id).order_by(Memory.tick.desc()).limit(200))).scalars().all()
        links = (await session.execute(select(TrustCounter).where(TrustCounter.world_id == world_id))).scalars().all()
    return {"memories": [{"citizen_id": m.citizen_id, "tick": m.tick, "text": m.text, "kind": m.kind} for m in memories],
            "links": [{"source": l.citizen_id, "target": l.partner_id, "trades": l.successful_trades} for l in links]}


@router.post("/worlds/{world_id}/status", response_model=WorldSummary)
async def change_status(world_id: uuid.UUID, request: Request, paused: bool) -> WorldSummary:
    async with request.app.state.sessionmaker() as session:
        world = await repo.get_world(session, world_id)
        if world is None:
            raise HTTPException(404, "world not found")
        world.status = "paused" if paused else "running"
        await session.commit()
    if not paused:
        await request.app.state.runners.ensure_running(world_id)
    return _world_summary(world)


@router.post("/worlds/{world_id}/speed", response_model=WorldSummary)
async def change_speed(world_id: uuid.UUID, request: Request, speed: int = Query(...)) -> WorldSummary:
    if speed not in (1, 5, 10):
        raise HTTPException(422, "Speed must be 1, 5 or 10")
    async with request.app.state.sessionmaker() as session:
        world = await repo.get_world(session, world_id)
        if world is None:
            raise HTTPException(404, "World not found")
        world.config = {**world.config, "speed": speed}
        await session.commit()
    return _world_summary(world)


@router.get("/worlds/{world_id}/state")
async def live_state(world_id: uuid.UUID, request: Request) -> dict:
    from synapse_domain.serialize import to_dict
    runner = request.app.state.runners.get(world_id)
    if runner and runner.engine:
        return runner.committed_snapshot or to_dict(runner.engine.state)
    async with request.app.state.sessionmaker() as session:
        snap = await repo.latest_snapshot(session, world_id)
    if snap is None:
        raise HTTPException(404, "world not found")
    return snap.state


@router.get("/worlds/{world_id}/preview")
async def world_preview(world_id: uuid.UUID, request: Request) -> dict:
    """Serve only an already-committed in-memory state for the CDN preview.

    A cache fill must never start a runner or query Supabase. During recovery
    the CDN can serve its previous checkpoint while this endpoint returns 503.
    """
    runner = request.app.state.runners.get(world_id)
    if runner is None or runner.committed_snapshot is None:
        raise HTTPException(503, "World checkpoint is warming up")
    return runner.committed_snapshot


from .research_lab import bounded_experiment

@router.get("/experiments/compare")
@bounded_experiment
def compare(scenario: str = "baseline", seed: int = 42, population: int = 32, ticks: int = 200) -> dict:
    from time import perf_counter
    from statistics import quantiles
    from synapse_domain import Engine, Planner, RandomPolicy, generate_world, state_hash
    if scenario not in PRESETS or not 1 <= population <= 100 or not 10 <= ticks <= 500:
        raise HTTPException(422, "Invalid experiment configuration")
    config = PRESETS[scenario].with_overrides(seed=seed, population=population)
    results = []
    for name, policy in (("random", RandomPolicy), ("utility", Planner)):
        engine = Engine(generate_world(config), policy_factory=policy)
        times = []
        rejected = 0
        for _ in range(ticks):
            start = perf_counter()
            events = engine.step()
            times.append((perf_counter() - start) * 1000)
            rejected += sum(e.kind == "command_rejected" for e in events)
        results.append({"policy": name, **sample(engine.state).to_dict(), "p95_ms": round(quantiles(times, n=20)[-1], 3),
                        "ticks_per_second": round(ticks * 1000 / sum(times), 1), "rejected_commands": rejected,
                        "state_hash": state_hash(engine.state)})
    return {"scenario": scenario, "seed": seed, "population": population, "ticks": ticks, "results": results}

@router.get("/worlds/{world_id}/checkpoints")
async def checkpoints(world_id: uuid.UUID, request: Request) -> list[int]:
    from sqlalchemy import select
    from .models import Snapshot
    async with request.app.state.sessionmaker() as session:
        ticks = (await session.execute(select(Snapshot.tick).where(Snapshot.world_id == world_id).order_by(Snapshot.tick))).scalars().all()
    return list(ticks)


@router.get("/worlds/{world_id}/checkpoints/{tick}")
async def checkpoint(world_id: uuid.UUID, tick: int, request: Request) -> dict:
    from sqlalchemy import select
    from .models import Snapshot
    async with request.app.state.sessionmaker() as session:
        snap = (await session.execute(select(Snapshot).where(Snapshot.world_id == world_id, Snapshot.tick == tick))).scalar_one_or_none()
    if snap is None:
        raise HTTPException(404, "Checkpoint does not exist")
    return {key: value for key, value in snap.state.items() if key != "checkpoint_intelligence"}


@router.get("/worlds/{world_id}/checkpoint-labels")
async def checkpoint_labels(world_id: uuid.UUID, request: Request) -> dict[int, str]:
    from sqlalchemy import select
    from .models import Snapshot
    async with request.app.state.sessionmaker() as session:
        rows = (await session.scalars(select(Snapshot).where(Snapshot.world_id == world_id))).all()
    return {row.tick: row.state["checkpoint_label"] for row in rows if row.state.get("checkpoint_label")}


@router.post("/worlds/{world_id}/checkpoints/{tick}/pin")
async def pin_checkpoint(world_id: uuid.UUID, tick: int, request: Request,
                         label: str = Query(..., min_length=1, max_length=60)) -> dict:
    from sqlalchemy import func, select
    from .models import Snapshot
    if not label.strip():
        raise HTTPException(422, "Checkpoint name cannot be blank")
    async with request.app.state.sessionmaker() as session:
        # Serialize per-world pin operations to keep the storage cap reliable.
        await session.execute(select(func.pg_advisory_xact_lock(84522, world_id.int % (2**31-1))))
        snap = await session.get(Snapshot, (world_id, tick))
        if snap is None:
            raise HTTPException(404, "Checkpoint does not exist")
        count = await session.scalar(select(func.count()).select_from(Snapshot).where(
            Snapshot.world_id == world_id, Snapshot.state["checkpoint_label"].as_string().is_not(None)))
        if not snap.state.get("checkpoint_label") and count >= 12:
            raise HTTPException(409, "At most 12 saved checkpoints per world")
        snap.state = {**snap.state, "checkpoint_label": label.strip()}
        await session.commit()
    return {"tick": tick, "label": label.strip()}


@router.post("/worlds/{world_id}/checkpoints/{tick}/branch", response_model=WorldSummary, status_code=201)
async def branch(world_id: uuid.UUID, tick: int, request: Request) -> WorldSummary:
    from sqlalchemy import select
    from .models import Citizen, Event, Memory, Snapshot, World
    from .memory.store import generate_semantic_facts, restore_checkpoint_intelligence
    async with request.app.state.sessionmaker() as session:
        parent = await repo.get_world(session, world_id)
        snap = (await session.execute(select(Snapshot).where(Snapshot.world_id == world_id, Snapshot.tick == tick))).scalar_one_or_none()
        if parent is None or snap is None:
            raise HTTPException(404, "Checkpoint does not exist")
        child = World(scenario_id=parent.scenario_id, seed=parent.seed, config=parent.config, tick=snap.tick, version=snap.state["version"])
        session.add(child)
        await session.flush()
        session.add(Snapshot(world_id=child.id, tick=snap.tick, last_seq=snap.last_seq, state=snap.state, hash=snap.hash))
        for citizen in snap.state["citizens"]:
            session.add(Citizen(world_id=child.id, id=citizen["id"], tick=snap.tick, state=citizen))
        intelligence = snap.state.get("checkpoint_intelligence")
        if intelligence is not None:
            await restore_checkpoint_intelligence(session, child.id, intelligence)
        else:
            # Legacy checkpoints lack historic semantic versions. Rebuild from retained
            # trades and copy only episodic records that existed at the checkpoint.
            memories = (await session.scalars(select(Memory).where(
                Memory.world_id == parent.id, Memory.tick <= tick,
                Memory.kind == "episodic"))).all()
            for m in memories:
                session.add(Memory(world_id=child.id, citizen_id=m.citizen_id, tick=m.tick,
                                   text=m.text, importance=m.importance, embedding=m.embedding,
                                   source_event_seq=m.source_event_seq, kind=m.kind, subject_id=m.subject_id))
            trades = (await session.scalars(select(Event).where(
                Event.world_id == parent.id, Event.seq <= snap.last_seq,
                Event.kind == "trade_accepted").order_by(Event.seq))).all()
            await generate_semantic_facts(session, child.id, trades)
        await session.commit()
    await request.app.state.runners.ensure_running(child.id)
    return _world_summary(child)



@router.get("/worlds/{world_id}/citizens/{citizen_id}/recall")
async def recall(world_id: uuid.UUID, citizen_id: int, request: Request, q: str = "trade") -> dict:
    from time import perf_counter
    from .memory.embedder import build_embedder
    from .memory.store import retrieve
    if not q.strip() or len(q) > 300:
        raise HTTPException(422, "Query must contain 1–300 characters")
    embedder = build_embedder()
    started = perf_counter()
    async with request.app.state.sessionmaker() as session:
        rows = await retrieve(session, world_id, citizen_id, q, embedder)
    return {"query": q, "latency_ms": round((perf_counter() - started) * 1000, 2),
            "semantic_available": embedder.available(),
            "memories": [{"citizen_id": m.citizen_id, "tick": m.tick, "text": m.text, "kind": m.kind, "source_event_seq": m.source_event_seq} for m in rows]}
