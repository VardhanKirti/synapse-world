"""Guide §12 acceptance: initial snapshot contains seq/version; client gets
ordered deltas afterward. httpx's ASGITransport doesn't speak WebSocket, so
this drives the stack with a real ASGI server over a loopback socket."""

import asyncio

import pytest
import uvicorn
import websockets


@pytest.fixture
async def running_server(app):
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    # bind an ephemeral port ourselves so we know it before serve() runs
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    config.port = port
    task = asyncio.create_task(server.serve())
    for _ in range(100):
        if server.started:
            break
        await asyncio.sleep(0.05)
    yield f"ws://127.0.0.1:{port}"
    server.should_exit = True
    await task


async def test_stream_sends_snapshot_then_deltas(client, running_server):
    r = await client.post("/worlds", json={"scenario_id": "baseline", "seed": 3})
    world_id = r.json()["id"]

    async with websockets.connect(f"{running_server}/worlds/{world_id}/stream") as ws:
        import json

        first = json.loads(await ws.recv())
        assert first["type"] == "snapshot"
        assert first["tick"] >= 0
        assert "state" in first

        second = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert second["type"] == "delta"
        assert second["tick"] == first["tick"] + 1
        assert "events" in second
        assert "citizens" in second
        assert len(second["citizens"]) == 12
        assert {"id", "pos", "alive", "action"} <= set(second["citizens"][0])

        last_seen = second["tick"]

    async with websockets.connect(f"{running_server}/worlds/{world_id}/stream") as ws:
        snapshot = json.loads(await ws.recv())
        assert snapshot["tick"] >= last_seen
        delta = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert delta["tick"] == snapshot["tick"] + 1
