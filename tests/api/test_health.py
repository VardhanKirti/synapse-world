async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_scenarios_lists_presets(client):
    r = await client.get("/scenarios")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"baseline", "water_crisis", "trade_boom"}
