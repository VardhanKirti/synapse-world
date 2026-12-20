"""FastAPI application factory and lifespan (startup/shutdown)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import get_sessionmaker
from .routes import router
from .runner import RunnerRegistry
from .ws import ConnectionManager

logging.basicConfig(level=logging.INFO)


def create_app() -> FastAPI:
    manager = ConnectionManager()
    sessionmaker = get_sessionmaker()
    runners = RunnerRegistry(sessionmaker, manager.broadcast)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.sessionmaker = sessionmaker
        app.state.manager = manager
        app.state.runners = runners
        yield
        await runners.stop_all()

    app = FastAPI(title="Synapse World API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("synapse_api.main:app", host="0.0.0.0", port=8000, reload=False)
