import asyncio
import uuid

from sqlalchemy import select

from synapse_api import repo
from synapse_api.config import settings
from synapse_api.models import Command, Event, Memory, Snapshot, World
from synapse_api.retention import prune_world


async def _world(session) -> uuid.UUID:
    row = World(scenario_id="baseline", seed=1, config={}, tick=0, version=0)
    session.add(row)
    await session.flush()
    return row.id


async def test_prune_keeps_only_newest_snapshots(sessionmaker):
    async with sessionmaker() as session:
        world_id = await _world(session)
        for tick in (0, 100, 200, 300, 400):
            session.add(Snapshot(world_id=world_id, tick=tick, last_seq=tick, state={}, hash="h"))
        await session.commit()

        await prune_world(session, world_id, current_tick=400)
        await session.commit()

    async with sessionmaker() as session:
        remaining = sorted((await session.execute(
            select(Snapshot.tick).where(Snapshot.world_id == world_id)
        )).scalars())
    assert remaining == [200, 300, 400][-settings.snapshot_retention_count:]


async def test_prune_deletes_only_applied_commands_before_oldest_kept_snapshot(sessionmaker):
    async with sessionmaker() as session:
        world_id = await _world(session)
        # 5 snapshots, retention keeps the newest `snapshot_retention_count`
        # (3 by default) -> oldest kept is tick 200.
        for tick in (0, 100, 200, 300, 400):
            session.add(Snapshot(world_id=world_id, tick=tick, last_seq=tick, state={}, hash="h"))
        # applied before the oldest kept snapshot -> prunable; applied at or
        # after it -> kept; still queued (tick is None) -> never touched.
        session.add(Command(world_id=world_id, idempotency_key="a", kind="set_regeneration", params={},
                             status="applied", tick=10))
        session.add(Command(world_id=world_id, idempotency_key="b", kind="set_regeneration", params={},
                             status="applied", tick=250))
        session.add(Command(world_id=world_id, idempotency_key="c", kind="set_regeneration", params={},
                             status="queued", tick=None))
        await session.commit()

        await prune_world(session, world_id, current_tick=400)
        await session.commit()

    async with sessionmaker() as session:
        remaining = {
            (c.idempotency_key, c.tick)
            for c in (await session.execute(select(Command).where(Command.world_id == world_id))).scalars()
        }
    assert remaining == {("b", 250), ("c", None)}


async def test_prune_events_respects_notable_vs_routine_windows(sessionmaker):
    async with sessionmaker() as session:
        world_id = await _world(session)
        current_tick = settings.notable_event_retention_ticks + 100
        old_routine_tick = current_tick - settings.event_retention_ticks - 1
        recent_routine_tick = current_tick - 1
        old_notable_tick = current_tick - settings.notable_event_retention_ticks - 1
        session.add_all([
            Event(world_id=world_id, seq=1, tick=old_routine_tick, kind="gathered", payload={}, version=0),
            Event(world_id=world_id, seq=2, tick=recent_routine_tick, kind="gathered", payload={}, version=0),
            Event(world_id=world_id, seq=3, tick=old_routine_tick, kind="citizen_died", payload={}, version=0),
            Event(world_id=world_id, seq=4, tick=old_notable_tick, kind="citizen_died", payload={}, version=0),
        ])
        await session.commit()

        await prune_world(session, world_id, current_tick=current_tick)
        await session.commit()

    async with sessionmaker() as session:
        remaining = sorted((await session.execute(
            select(Event.seq).where(Event.world_id == world_id)
        )).scalars())
    # seq 1 (old + routine) pruned; seq 2 (recent routine) kept; seq 3 (old
    # but notable, within the notable window) kept; seq 4 (old notable,
    # past even the longer window) pruned.
    assert remaining == [2, 3]


async def test_prune_memories_keeps_important_and_semantic_regardless_of_age(sessionmaker):
    async with sessionmaker() as session:
        world_id = await _world(session)
        current_tick = settings.memory_retention_ticks + 100
        old_tick = current_tick - settings.memory_retention_ticks - 1
        session.add_all([
            Memory(world_id=world_id, citizen_id=0, tick=old_tick, text="low importance old",
                   importance=settings.memory_importance_floor - 1, kind="episodic"),
            Memory(world_id=world_id, citizen_id=0, tick=old_tick, text="high importance old",
                   importance=1000, kind="episodic"),
            Memory(world_id=world_id, citizen_id=0, tick=current_tick, text="low importance recent",
                   importance=settings.memory_importance_floor - 1, kind="episodic"),
            Memory(world_id=world_id, citizen_id=0, tick=old_tick, text="old semantic fact",
                   importance=settings.memory_importance_floor - 1, kind="semantic", subject_id=1),
        ])
        await session.commit()

        await prune_world(session, world_id, current_tick=current_tick)
        await session.commit()

    async with sessionmaker() as session:
        remaining_texts = {
            m.text for m in (await session.execute(select(Memory).where(Memory.world_id == world_id))).scalars()
        }
    assert remaining_texts == {"high importance old", "low importance recent", "old semantic fact"}


async def test_prune_is_idempotent_and_reports_counts(sessionmaker):
    async with sessionmaker() as session:
        world_id = await _world(session)
        for tick in (0, 100, 200, 300):
            session.add(Snapshot(world_id=world_id, tick=tick, last_seq=tick, state={}, hash="h"))
        await session.commit()

        deleted = await prune_world(session, world_id, current_tick=300)
        await session.commit()
    assert deleted["snapshots"] == 1  # tick 0 pruned, keeping 100/200/300

    async with sessionmaker() as session:
        deleted_again = await prune_world(session, world_id, current_tick=300)
        await session.commit()
    assert deleted_again["snapshots"] == 0


async def test_runner_restarts_fine_after_pruning_has_actually_run(app, client, sessionmaker, monkeypatch):
    """Guide/coordinator acceptance: pruning must never break the restart/
    catch-up guarantee (test_recovery.py's own scenario), even once it has
    genuinely deleted old snapshots/commands/events. Uses tiny retention
    windows so several prune passes actually fire during a short test run,
    rather than asserting this only holds in principle."""
    monkeypatch.setattr(settings, "snapshot_every_ticks", 3)
    monkeypatch.setattr(settings, "snapshot_retention_count", 2)
    monkeypatch.setattr(settings, "event_retention_ticks", 2)
    monkeypatch.setattr(settings, "notable_event_retention_ticks", 2)

    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 3})
    world_id = r.json()["id"]

    for _ in range(50):
        await asyncio.sleep(0.1)
        if (await client.get(f"/worlds/{world_id}")).json()["tick"] > 15:
            break

    async with sessionmaker() as session:
        snaps_before = sorted((await session.execute(
            select(Snapshot.tick).where(Snapshot.world_id == uuid.UUID(world_id))
        )).scalars())
    # Pruning actually ran and discarded something, not just "didn't crash".
    assert len(snaps_before) <= settings.snapshot_retention_count
    assert len(snaps_before) >= 1

    runner = app.state.runners.get(uuid.UUID(world_id))
    tick_before = runner.engine.state.tick
    await runner.stop()

    new_runner = await app.state.runners.ensure_running(uuid.UUID(world_id))
    assert new_runner.engine is not None
    assert new_runner.engine.state.tick >= min(snaps_before)

    for _ in range(50):
        await asyncio.sleep(0.1)
        if (await client.get(f"/worlds/{world_id}")).json()["tick"] > tick_before:
            break
    world_after = (await client.get(f"/worlds/{world_id}")).json()
    assert world_after["tick"] > tick_before
