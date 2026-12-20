import asyncio

import pytest
from sqlalchemy import select

from synapse_domain import PRESETS, generate_world
from synapse_domain.model import Resource

from synapse_api import repo
from synapse_api.ai.orchestrator import CRISIS_THRESHOLD, DeliberationOrchestrator
from synapse_api.ai.providers.fake import FakeProvider
from synapse_api.config import settings
from synapse_api.models import Command


@pytest.fixture(autouse=True)
def _enable_groq(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    yield
    monkeypatch.setattr(settings, "groq_api_key", "")


def _new_state(seed: int):
    return generate_world(PRESETS["baseline"].with_overrides(seed=seed))


async def test_crisis_citizen_triggers_and_queues_a_directive(sessionmaker):
    async with sessionmaker() as session:
        world = await repo.create_world(session, "baseline", seed=1, population=None)
        world_id = world.id

    state = _new_state(1)
    state.citizens[0].hunger = CRISIS_THRESHOLD + 50
    state.citizens[0].inventory[Resource.FOOD] = 0  # in case the preset starts citizens stocked

    responded = FakeProvider("groq_primary", respond=lambda req: FakeProvider._default(req))
    orchestrator = DeliberationOrchestrator(sessionmaker, lambda: {"groq_primary": responded})

    tasks = orchestrator.maybe_trigger(state, world_id)
    assert len(tasks) == 1
    await asyncio.gather(*tasks)

    async with sessionmaker() as session:
        rows = (await session.execute(select(Command).where(Command.world_id == world_id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].kind == "ai_directive"
    assert rows[0].params["citizen_id"] == state.citizens[0].id


async def test_cooldown_prevents_retriggering_same_citizen(sessionmaker):
    async with sessionmaker() as session:
        world = await repo.create_world(session, "baseline", seed=2, population=None)
        world_id = world.id

    state = _new_state(2)
    state.citizens[0].hunger = CRISIS_THRESHOLD + 50
    orchestrator = DeliberationOrchestrator(sessionmaker, lambda: {"groq_primary": FakeProvider("groq_primary")})

    first = orchestrator.maybe_trigger(state, world_id)
    assert len(first) == 1
    await asyncio.gather(*first)

    second = orchestrator.maybe_trigger(state, world_id)  # same tick, still in crisis
    assert second == []  # cooldown suppresses an immediate re-trigger


async def test_no_crisis_means_no_trigger(sessionmaker):
    async with sessionmaker() as session:
        world = await repo.create_world(session, "baseline", seed=3, population=None)
        world_id = world.id

    state = _new_state(3)
    orchestrator = DeliberationOrchestrator(sessionmaker, lambda: {"groq_primary": FakeProvider("groq_primary")})
    assert orchestrator.maybe_trigger(state, world_id) == []
