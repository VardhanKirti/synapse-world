import uuid

from sqlalchemy import select

from synapse_domain.events import Event

from synapse_api.memory.store import TRUST_THRESHOLD, generate_semantic_facts
from synapse_api.models import Memory


def _trade(seq, tick, from_id, to_id):
    return Event(seq=seq, tick=tick, kind="trade_accepted", payload={
        "from_id": from_id, "to_id": to_id, "give": "food", "give_qty": 2, "want": "wood", "want_qty": 1,
    })


async def test_below_threshold_creates_no_fact(sessionmaker):
    world_id = uuid.uuid4()
    async with sessionmaker() as session:
        changed = await generate_semantic_facts(session, world_id, [_trade(1, 1, 0, 1)])
        await session.commit()
    assert changed == 0

    async with sessionmaker() as session:
        rows = (await session.execute(select(Memory).where(Memory.world_id == world_id))).scalars().all()
    assert rows == []


async def test_reaching_threshold_creates_one_fact_per_citizen(sessionmaker):
    world_id = uuid.uuid4()
    events = [_trade(i, i, 0, 1) for i in range(1, TRUST_THRESHOLD + 1)]
    async with sessionmaker() as session:
        for ev in events:
            await generate_semantic_facts(session, world_id, [ev])
        await session.commit()

    async with sessionmaker() as session:
        rows = (await session.execute(
            select(Memory).where(Memory.world_id == world_id, Memory.kind == "semantic")
        )).scalars().all()
    by_citizen = {r.citizen_id: r for r in rows}
    assert set(by_citizen) == {0, 1}
    assert by_citizen[0].subject_id == 1
    assert by_citizen[1].subject_id == 0
    assert str(TRUST_THRESHOLD) in by_citizen[0].text


async def test_further_trades_update_the_same_row_not_a_new_one(sessionmaker):
    world_id = uuid.uuid4()
    async with sessionmaker() as session:
        for i in range(1, TRUST_THRESHOLD + 3):
            await generate_semantic_facts(session, world_id, [_trade(i, i, 0, 1)])
        await session.commit()

    async with sessionmaker() as session:
        rows = (await session.execute(
            select(Memory).where(Memory.world_id == world_id, Memory.citizen_id == 0, Memory.kind == "semantic")
        )).scalars().all()
    assert len(rows) == 1
    assert str(TRUST_THRESHOLD + 2) in rows[0].text


async def test_different_pairs_tracked_independently(sessionmaker):
    world_id = uuid.uuid4()
    events = [_trade(i, i, 0, 1) for i in range(1, TRUST_THRESHOLD + 1)] + [_trade(100, 100, 0, 2)]
    async with sessionmaker() as session:
        for ev in events:
            await generate_semantic_facts(session, world_id, [ev])
        await session.commit()

    async with sessionmaker() as session:
        rows = (await session.execute(
            select(Memory).where(Memory.world_id == world_id, Memory.citizen_id == 0, Memory.kind == "semantic")
        )).scalars().all()
    # citizen 0 has a trusted-partner fact about 1 (met threshold) but not
    # about 2 (only one trade so far).
    subjects = {r.subject_id for r in rows}
    assert subjects == {1}


async def test_non_trade_events_are_ignored(sessionmaker):
    world_id = uuid.uuid4()
    events = [Event(seq=1, tick=1, kind="citizen_died", payload={"citizen_id": 0, "cause": "thirst"})]
    async with sessionmaker() as session:
        changed = await generate_semantic_facts(session, world_id, events)
        await session.commit()
    assert changed == 0
