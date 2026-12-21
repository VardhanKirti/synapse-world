import asyncio
import uuid

from synapse_api import runner
from synapse_api.ws import ConnectionManager
from synapse_api.routes import world_preview
from fastapi import HTTPException
from types import SimpleNamespace
import pytest


async def test_concurrent_start_and_restart_share_one_runner(monkeypatch):
    starts = []

    class FakeRunner:
        def __init__(self, world_id, sessionmaker, broadcast):
            self.running = False
            self.stopped = False

        async def start(self):
            starts.append(self)
            await asyncio.sleep(0)
            self.running = True
            return True

        async def stop(self):
            self.stopped = True
            self.running = False

    monkeypatch.setattr(runner, "WorldRunner", FakeRunner)
    registry = runner.RunnerRegistry(None, None)
    world_id = uuid.uuid4()
    first, second = await asyncio.gather(
        registry.ensure_running(world_id), registry.ensure_running(world_id)
    )
    assert first is second
    assert len(starts) == 1

    first.running = False
    replacement = await registry.ensure_running(world_id)
    assert first.stopped
    assert replacement.running
    assert len(starts) == 2


async def test_idle_stream_exits_when_client_disconnects():
    class DisconnectedSocket:
        async def receive(self):
            return {"type": "websocket.disconnect"}

    manager = ConnectionManager()
    queue = await manager.connect(uuid.uuid4())
    await asyncio.wait_for(manager.pump(DisconnectedSocket(), queue), timeout=1)


async def test_preview_uses_committed_state_without_database_access():
    world_id = uuid.uuid4()
    runners = {world_id: SimpleNamespace(committed_snapshot={"tick": 42}, running=True)}
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(runners=runners)))
    assert await world_preview(world_id, request) == {"tick": 42}
    with pytest.raises(HTTPException) as exc:
        await world_preview(uuid.uuid4(), request)
    assert exc.value.status_code == 503
