"""FastAPI application factory and lifespan (startup/shutdown)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import repo
from .config import settings
from .db import get_sessionmaker
from .research_lab import router as research_router
from .routes import router
from .runner import RunnerRegistry
from .ws import ConnectionManager

logger = logging.getLogger("synapse.supervisor")

logging.basicConfig(level=logging.INFO)
# httpx logs every request URL at INFO, and Gemini's API key travels in the query string: never let it reach a log.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

SUPERVISOR_INTERVAL_SECONDS = 30


async def resume_running_worlds(sessionmaker, runners: RunnerRegistry) -> None:
    """Start a runner for every world with status 'running' that has none
    live. Nothing else restarts worlds after a redeploy, crash or host
    restart, so without this the simulation stays frozen until a client
    happens to connect."""
    async with sessionmaker() as session:
        world_ids = await repo.list_running_worlds(session)
    for world_id in world_ids:
        runner = runners.get(world_id)
        if runner is not None and runner.running:
            continue
        try:
            await runners.ensure_running(world_id)
            logger.info("world %s is running", world_id)
        except Exception as exc:  # e.g. advisory lock still held by an old instance during a deploy
            logger.warning("world %s not started yet: %s", world_id, exc)


async def _supervise(sessionmaker, runners: RunnerRegistry) -> None:
    while True:
        try:
            await resume_running_worlds(sessionmaker, runners)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("world supervisor pass failed")
        await asyncio.sleep(SUPERVISOR_INTERVAL_SECONDS)


def create_app() -> FastAPI:
    manager = ConnectionManager()
    sessionmaker = get_sessionmaker()
    runners = RunnerRegistry(sessionmaker, manager.broadcast)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.sessionmaker = sessionmaker
        app.state.manager = manager
        app.state.runners = runners
        supervisor = asyncio.create_task(_supervise(sessionmaker, runners))
        try:
            yield
        finally:
            supervisor.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await supervisor
            await runners.stop_all()

    app = FastAPI(title="Synapse World API", version="0.1.0", lifespan=lifespan)
    @app.middleware("http")
    async def authorize_mutation(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            token = settings.mutation_api_token
            if settings.require_mutation_auth or token:
                supplied = request.headers.get("Authorization", "")
                if not token or not secrets.compare_digest(supplied, f"Bearer {token}"):
                    return JSONResponse({"detail": "Mutation authorization required"}, status_code=401)
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(research_router)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("synapse_api.main:app", host="0.0.0.0", port=8000, reload=False)

