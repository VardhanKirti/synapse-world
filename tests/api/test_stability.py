import uuid
import pytest

from synapse_api.ws import ConnectionManager, MAX_QUEUE


@pytest.mark.asyncio
async def test_full_websocket_queue_delivers_resync():
    manager = ConnectionManager()
    world = uuid.uuid4()
    queue = await manager.connect(world)
    for tick in range(MAX_QUEUE + 1):
        await manager.broadcast(world, {"type": "delta", "tick": tick})
    assert await queue.get() == {"type": "resync_required"}
    await manager.broadcast(world, {"type": "delta", "tick": MAX_QUEUE + 1})
    assert queue.empty()


@pytest.mark.asyncio
async def test_public_mutations_require_token(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from synapse_api.config import settings
    from synapse_api.main import create_app

    monkeypatch.setattr(settings, "require_mutation_auth", True)
    monkeypatch.setattr(settings, "mutation_api_token", "local-test-token")
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.post("/worlds", json={})).status_code == 401
        assert (await client.post("/worlds", json={}, headers={"Authorization": "Bearer wrong"})).status_code == 401
        assert (await client.post("/worlds", json={"population": 0}, headers={"Authorization": "Bearer local-test-token"})).status_code == 422


def test_civilization_study_returns_real_paired_measurements():
    from synapse_api.research_lab import civilization_suite
    result = civilization_suite("personality", 7, 12, 10, 2)
    assert len(result["runs"]) == 4
    assert {r["seed"] for r in result["runs"]} == {7, 8}
    assert all(r["conservation_violations"] == 0 for r in result["runs"])
    assert all(r["state_hash"] for r in result["runs"])
