"""WebSocket connection manager: fan-out of per-world deltas to clients.

Contract (guide §12): initial message is a full snapshot with ``seq``/
``version``; subsequent messages are deltas with ``seq``/``tick``/events.
Slow clients are disconnected with a resync instruction rather than allowed
to build an unbounded queue.
"""

from __future__ import annotations

import asyncio
import uuid

from fastapi import WebSocket

MAX_QUEUE = 64


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: dict[uuid.UUID, set[asyncio.Queue]] = {}

    async def connect(self, world_id: uuid.UUID) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=MAX_QUEUE)
        self._clients.setdefault(world_id, set()).add(queue)
        return queue

    def disconnect(self, world_id: uuid.UUID, queue: asyncio.Queue) -> None:
        clients = self._clients.get(world_id)
        if clients is not None:
            clients.discard(queue)
            if not clients:
                del self._clients[world_id]

    async def broadcast(self, world_id: uuid.UUID, message: dict) -> None:
        for queue in list(self._clients.get(world_id, ())):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                # Slow consumer: tell it to resync instead of growing memory.
                self.disconnect(world_id, queue)
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"type": "resync_required"})

    async def pump(self, websocket: WebSocket, queue: asyncio.Queue, after_tick: int = -1) -> None:
        async def wait_for_disconnect() -> None:
            while (await websocket.receive())["type"] != "websocket.disconnect":
                pass

        sender = asyncio.create_task(self._send_frames(websocket, queue, after_tick))
        receiver = asyncio.create_task(wait_for_disconnect())
        try:
            done, _ = await asyncio.wait((sender, receiver), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in (sender, receiver):
                task.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)

    async def _send_frames(self, websocket: WebSocket, queue: asyncio.Queue, after_tick: int) -> None:
        while True:
            message = await queue.get()
            if message.get("type") == "delta" and message["tick"] <= after_tick:
                continue
            await websocket.send_json(message)
            if message.get("type") == "resync_required":
                break
