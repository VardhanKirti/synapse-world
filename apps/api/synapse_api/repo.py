"""Persistence functions. No simulation logic lives here — only SQL."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from synapse_domain import Event, PRESETS, generate_world, state_hash
from synapse_domain.serialize import to_dict

from .models import Citizen, Command, Event as EventRow, Snapshot, World


# --------------------------------------------------------------- advisory lock
def _lock_key(world_id: uuid.UUID) -> int:
    """Fold a UUID into a signed 64-bit int for pg_advisory_lock(bigint)."""
    value = world_id.int & ((1 << 63) - 1)
    return value


async def try_acquire_world_lock(session: AsyncSession, world_id: uuid.UUID) -> bool:
    result = await session.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": _lock_key(world_id)})
    return bool(result.scalar())


async def release_world_lock(session: AsyncSession, world_id: uuid.UUID) -> None:
    await session.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _lock_key(world_id)})


# --------------------------------------------------------------------- worlds
async def create_world(session: AsyncSession, scenario_id: str, seed: int | None, population: int | None, ai_mode: str = "hybrid", memory_enabled: bool = True) -> World:
    config = PRESETS[scenario_id]
    overrides: dict = {}
    if seed is not None:
        overrides["seed"] = seed
    if population is not None:
        overrides["population"] = population
    if overrides:
        config = config.with_overrides(**overrides)
    state = generate_world(config)

    row = World(scenario_id=scenario_id, seed=config.seed, config={**config.to_dict(), "ai_mode": ai_mode, "memory_enabled": memory_enabled, "speed": 1}, tick=0, version=0)
    session.add(row)
    await session.flush()  # assign row.id

    snapshot_dict = to_dict(state)
    session.add(Snapshot(world_id=row.id, tick=0, last_seq=0, state=snapshot_dict, hash=state_hash(state)))
    for c in state.citizens:
        session.add(Citizen(world_id=row.id, id=c.id, tick=0, state=snapshot_dict["citizens"][c.id]))
    await session.commit()
    return row


async def get_world(session: AsyncSession, world_id: uuid.UUID) -> World | None:
    return await session.get(World, world_id)


async def list_running_worlds(session: AsyncSession) -> list[uuid.UUID]:
    result = await session.execute(select(World.id).where(World.status == "running"))
    return list(result.scalars().all())


async def update_world_progress(session: AsyncSession, world_id: uuid.UUID, tick: int, version: int) -> None:
    world = await session.get(World, world_id)
    if world is not None:
        world.tick = tick
        world.version = version


# -------------------------------------------------------------------- events
async def append_events(session: AsyncSession, world_id: uuid.UUID, events: list[Event]) -> None:
    """Insert is idempotent on (world_id, seq): if a catch-up replay (see
    ``runner.WorldRunner._catch_up``) ever re-ticks a range whose events were
    already durably committed, re-inserting the identical row is a no-op
    rather than a constraint violation (guide §03 "idempotent result
    application")."""
    if not events:
        return
    stmt = pg_insert(EventRow).values(
        [
            {"world_id": world_id, "seq": e.seq, "tick": e.tick, "kind": e.kind, "payload": e.payload, "version": e.tick}
            for e in events
        ]
    )
    stmt = stmt.on_conflict_do_nothing(index_elements=["world_id", "seq"])
    await session.execute(stmt)


async def get_events_after(session: AsyncSession, world_id: uuid.UUID, after_seq: int, limit: int = 500) -> list[EventRow]:
    stmt = (
        select(EventRow)
        .where(EventRow.world_id == world_id, EventRow.seq > after_seq)
        .order_by(EventRow.seq)
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars())


# ----------------------------------------------------------------- snapshots
async def save_snapshot(session: AsyncSession, world_id: uuid.UUID, tick: int, last_seq: int, state_dict: dict, hash_: str) -> None:
    session.add(Snapshot(world_id=world_id, tick=tick, last_seq=last_seq, state=state_dict, hash=hash_))


async def latest_snapshot(session: AsyncSession, world_id: uuid.UUID) -> Snapshot | None:
    stmt = select(Snapshot).where(Snapshot.world_id == world_id).order_by(Snapshot.tick.desc()).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


async def upsert_citizens(session: AsyncSession, world_id: uuid.UUID, tick: int, citizens_state: list[dict]) -> None:
    stmt = pg_insert(Citizen).values(
        [{"world_id": world_id, "id": c["id"], "tick": tick, "state": c} for c in citizens_state]
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[Citizen.world_id, Citizen.id],
        set_={"tick": stmt.excluded.tick, "state": stmt.excluded.state},
    )
    await session.execute(stmt)


async def get_citizen(session: AsyncSession, world_id: uuid.UUID, citizen_id: int) -> Citizen | None:
    return await session.get(Citizen, {"world_id": world_id, "id": citizen_id})


# ------------------------------------------------------------------ commands
async def enqueue_command(
    session: AsyncSession, world_id: uuid.UUID, kind: str, params: dict, idempotency_key: str
) -> tuple[Command, bool]:
    """Returns (command, created). ``created`` is False if the idempotency
    key was already seen for this world — the existing command is returned
    unchanged, so a retried client request never double-applies."""
    existing = (
        await session.execute(
            select(Command).where(Command.world_id == world_id, Command.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    row = Command(world_id=world_id, kind=kind, params=params, idempotency_key=idempotency_key, status="queued")
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row, True


async def claim_due_commands(session: AsyncSession, world_id: uuid.UUID, limit: int = 100) -> list[Command]:
    """SELECT ... FOR UPDATE SKIP LOCKED so a crashed/duplicate runner can
    never claim the same command twice (guide §11 "Queue implementation")."""
    stmt = (
        select(Command)
        .where(Command.world_id == world_id, Command.status == "queued")
        .order_by(Command.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return list((await session.execute(stmt)).scalars())


async def mark_command_result(
    session: AsyncSession, command_id: uuid.UUID, applied: bool, seq: int | None, tick: int | None, error: str | None
) -> None:
    row = await session.get(Command, command_id)
    if row is not None:
        row.status = "applied" if applied else ("error" if error else "rejected")
        row.seq = seq
        row.tick = tick
        row.error = error
        row.applied_at = datetime.now(UTC)


async def get_commands_in_tick_range(
    session: AsyncSession, world_id: uuid.UUID, from_tick_inclusive: int, to_tick_inclusive: int
) -> dict[int, list[Command]]:
    """Commands whose outcome was recorded in ``[from_tick_inclusive,
    to_tick_inclusive]``, grouped by tick and ordered as they were originally
    claimed (``created_at``) — used to replay a runner's in-memory state
    forward from a stale snapshot without re-persisting anything (see
    ``runner.WorldRunner._catch_up``)."""
    stmt = (
        select(Command)
        .where(
            Command.world_id == world_id,
            Command.tick.is_not(None),
            Command.tick >= from_tick_inclusive,
            Command.tick <= to_tick_inclusive,
        )
        .order_by(Command.tick, Command.created_at)
    )
    rows = list((await session.execute(stmt)).scalars())
    by_tick: dict[int, list[Command]] = {}
    for row in rows:
        by_tick.setdefault(row.tick, []).append(row)
    return by_tick


async def get_command(session: AsyncSession, command_id: uuid.UUID) -> Command | None:
    return await session.get(Command, command_id)
