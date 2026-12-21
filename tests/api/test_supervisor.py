"""A world left with status 'running' must be started again after its runner
dies (redeploy, crash, host restart). Paused worlds must stay paused.
"""

import uuid

from sqlalchemy import update
from synapse_api import repo
from synapse_api.main import resume_running_worlds
from synapse_api.models import World


async def test_running_world_without_live_runner_is_resumed(app, client, sessionmaker):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 5})
    world_id = uuid.UUID(r.json()["id"])
    runners = app.state.runners

    await runners.get(world_id).stop()  # runner gone, but the world is still 'running'
    assert runners.get(world_id).running is False

    await resume_running_worlds(sessionmaker, runners)

    assert runners.get(world_id).running is True


async def test_paused_world_is_not_resumed(app, client, sessionmaker):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 6})
    world_id = uuid.UUID(r.json()["id"])
    runners = app.state.runners

    await runners.get(world_id).stop()
    async with sessionmaker() as session:
        await session.execute(update(World).where(World.id == world_id).values(status="paused"))
        await session.commit()

    await resume_running_worlds(sessionmaker, runners)

    assert runners.get(world_id).running is False
    async with sessionmaker() as session:
        assert world_id not in await repo.list_running_worlds(session)
