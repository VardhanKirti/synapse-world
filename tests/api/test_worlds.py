import asyncio


async def test_create_and_fetch_world(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 5})
    assert r.status_code == 201
    world = r.json()
    assert world["scenario_id"] == "baseline"
    assert world["seed"] == 5
    assert world["status"] == "running"

    r2 = await client.get(f"/worlds/{world['id']}")
    assert r2.status_code == 200
    assert r2.json()["id"] == world["id"]


async def test_unknown_scenario_rejected():
    pass  # covered via client fixture below


async def test_create_world_rejects_unknown_scenario(client):
    r = await client.post("/worlds", json={"scenario_id": "not_a_real_scenario"})
    assert r.status_code == 422


async def test_get_missing_world_is_404(client):
    import uuid

    r = await client.get(f"/worlds/{uuid.uuid4()}")
    assert r.status_code == 404


async def test_world_runner_advances_ticks(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    for _ in range(50):
        await asyncio.sleep(0.1)
        tick = (await client.get(f"/worlds/{world_id}")).json()["tick"]
        if tick > 0:
            break
    assert tick > 0


async def test_citizen_endpoint_reflects_snapshot(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    r2 = await client.get(f"/worlds/{world_id}/citizens/0")
    assert r2.status_code == 200
    body = r2.json()
    assert body["id"] == 0
    assert "role" in body["state"]


async def test_metrics_endpoint(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    r2 = await client.get(f"/worlds/{world_id}/metrics")
    assert r2.status_code == 200
    body = r2.json()
    assert body["population"] == 12
    assert body["survival_pct"] == 100.0


async def test_budget_lists_all_providers_and_disabled_by_default(client):
    r = await client.get("/budget")
    assert r.status_code == 200
    providers = {p["provider"] for p in r.json()["providers"]}
    assert providers == {"groq_primary", "groq_secondary", "gemini", "claude"}
    # No provider keys are set in the test environment, so every provider
    # must report disabled (never fabricate availability).
    assert all(p["enabled"] is False for p in r.json()["providers"])


async def test_branch_restores_checkpoint_intelligence(client, sessionmaker):
    from uuid import UUID
    from sqlalchemy import select
    from synapse_api.models import Memory, Snapshot, TrustCounter

    parent = UUID((await client.post("/worlds", json={"seed": 8})).json()["id"])
    await client.post(f"/worlds/{parent}/status?paused=true")
    async with sessionmaker() as session:
        snap = await session.get(Snapshot, (parent, 0))
        snap.state = {**snap.state, "checkpoint_intelligence": {
            "memories": [{"citizen_id": 0, "tick": 0, "text": "checkpoint fact", "importance": 600,
                          "embedding": None, "source_event_seq": None, "kind": "semantic", "subject_id": 1}],
            "trust": [{"citizen_id": 0, "partner_id": 1, "successful_trades": 3}],
        }}
        session.add(Memory(world_id=parent, citizen_id=0, tick=1, text="future fact", importance=500))
        await session.commit()

    response = await client.post(f"/worlds/{parent}/checkpoints/0/branch")
    assert response.status_code == 201
    child = UUID(response.json()["id"])
    async with sessionmaker() as session:
        memories = (await session.scalars(select(Memory).where(Memory.world_id == child))).all()
        trust = (await session.scalars(select(TrustCounter).where(TrustCounter.world_id == child))).all()
        assert [m.text for m in memories if m.text in {"checkpoint fact", "future fact"}] == ["checkpoint fact"]
        assert any(c.successful_trades == 3 and c.citizen_id == 0 for c in trust)


async def test_experimental_world_speed_and_memory_settings(client):
    result = await client.post("/worlds", json={"seed": 91, "ai_mode": "rule", "memory_enabled": False})
    assert result.status_code == 201
    world = result.json()
    assert world["ai_mode"] == "rule" and world["memory_enabled"] is False
    speed = await client.post(f"/worlds/{world['id']}/speed?speed=5")
    assert speed.status_code == 200 and speed.json()["speed"] == 5
    assert (await client.post(f"/worlds/{world['id']}/speed?speed=2")).status_code == 422
    assert (await client.get(f"/worlds/{world['id']}/history?citizen_id=0")).status_code == 200


async def test_named_checkpoint_survives_retention(client, sessionmaker, monkeypatch):
    from uuid import UUID
    from synapse_api.config import settings
    from synapse_api.models import Snapshot
    from synapse_api.retention import prune_world
    world_id = UUID((await client.post("/worlds", json={"ai_mode": "rule"})).json()["id"])
    await client.post(f"/worlds/{world_id}/status?paused=true")
    response = await client.post(f"/worlds/{world_id}/checkpoints/0/pin?label=Founding")
    assert response.status_code == 200
    assert (await client.get(f"/worlds/{world_id}/checkpoint-labels")).json()["0"] == "Founding"
    monkeypatch.setattr(settings, "snapshot_retention_count", 1)
    async with sessionmaker() as session:
        initial = await session.get(Snapshot, (world_id, 0))
        session.add(Snapshot(world_id=world_id, tick=100, last_seq=0,
                             state={**initial.state, "checkpoint_label": None}, hash=initial.hash))
        await session.flush()
        await prune_world(session, world_id, 100)
        assert await session.get(Snapshot, (world_id, 0)) is not None
        await session.commit()


async def test_recorded_policy_and_memory_comparison(client):
    a = (await client.post("/worlds", json={"seed": 29, "population": 12, "ai_mode": "rule", "memory_enabled": False})).json()
    b = (await client.post("/worlds", json={"seed": 29, "population": 12, "ai_mode": "hybrid", "memory_enabled": True})).json()
    for world in (a,b):
        await client.post(f"/worlds/{world['id']}/status?paused=true")
    response = await client.get(f"/experiments/recorded-comparison?left={a['id']}&right={b['id']}")
    assert response.status_code == 200
    report = response.json()
    assert report["matched_initial_conditions_and_tick"]
    assert [w["memory_enabled"] for w in report["worlds"]] == [False, True]
    assert [w["ai_mode"] for w in report["worlds"]] == ["rule", "hybrid"]
    probe = await client.post(f"/worlds/{a['id']}/experiments/model-probe?provider=groq_primary")
    assert probe.status_code == 200 and not probe.json()["accepted"]
