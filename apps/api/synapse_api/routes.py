"""REST + WebSocket endpoints (guide §12 "Endpoints")."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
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
    async with sessionmaker() as session:
        world = await repo.create_world(session, body.scenario_id, body.seed, body.population)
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
async def get_budget() -> BudgetOut:
    """Stub until Phase 3's usage ledger exists; shape matches the final
    contract so the UI's budget indicator can be built against it now."""
    return BudgetOut(
        providers=[
            BudgetProviderStatus(provider="groq-20b", attempts_today=0, daily_cap=72, enabled=False),
            BudgetProviderStatus(provider="groq-120b", attempts_today=0, daily_cap=12, enabled=False),
            BudgetProviderStatus(provider="gemini-flash", attempts_today=0, daily_cap=12, enabled=False),
            BudgetProviderStatus(provider="claude", attempts_today=0, daily_cap=2, enabled=False),
        ]
    )


@router.websocket("/worlds/{world_id}/stream")
async def stream(websocket: WebSocket, world_id: uuid.UUID) -> None:
    await websocket.accept()
    sessionmaker = websocket.app.state.sessionmaker
    async with sessionmaker() as session:
        world = await repo.get_world(session, world_id)
        snap = await repo.latest_snapshot(session, world_id)
    if world is None or snap is None:
        await websocket.close(code=4404, reason="world not found")
        return

    queue = await websocket.app.state.manager.connect(world_id)
    try:
        await websocket.send_json(
            {"type": "snapshot", "tick": snap.tick, "seq": snap.last_seq, "version": world.version, "state": snap.state}
        )
        await websocket.app.state.manager.pump(websocket, queue)
    except WebSocketDisconnect:
        pass
    finally:
        websocket.app.state.manager.disconnect(world_id, queue)
