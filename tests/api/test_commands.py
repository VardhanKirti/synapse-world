import asyncio


async def test_command_is_idempotent(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    body = {"kind": "set_trade_friction", "params": {"pct": 10}, "idempotency_key": "req-1"}

    r1 = await client.post(f"/worlds/{world_id}/commands", json=body)
    assert r1.status_code == 202
    assert r1.json()["status"] == "queued"

    r2 = await client.post(f"/worlds/{world_id}/commands", json=body)
    assert r2.status_code == 202
    assert r2.json()["status"] == "duplicate"
    assert r2.json()["command_id"] == r1.json()["command_id"]


async def test_valid_command_is_eventually_applied(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    await client.post(
        f"/worlds/{world_id}/commands",
        json={"kind": "set_trade_friction", "params": {"pct": 7}, "idempotency_key": "a"},
    )
    applied = False
    for _ in range(50):
        await asyncio.sleep(0.1)
        events = (await client.get(f"/worlds/{world_id}/events")).json()
        if any(e["kind"] == "trade_friction_changed" for e in events):
            applied = True
            break
    assert applied


async def test_invalid_command_is_rejected_not_crashing(client):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 1})
    world_id = r.json()["id"]
    await client.post(
        f"/worlds/{world_id}/commands",
        json={"kind": "set_trade_friction", "params": {"pct": 9999}, "idempotency_key": "bad"},
    )
    rejected = False
    for _ in range(50):
        import asyncio as _asyncio

        await _asyncio.sleep(0.1)
        events = (await client.get(f"/worlds/{world_id}/events")).json()
        if any(e["kind"] == "command_rejected" for e in events):
            rejected = True
            break
    assert rejected
    # And the world is still ticking normally afterward.
    world = (await client.get(f"/worlds/{world_id}")).json()
    assert world["status"] == "running"
