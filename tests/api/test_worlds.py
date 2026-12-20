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
