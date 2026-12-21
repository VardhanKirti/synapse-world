"""FastAPI application factory and lifespan (startup/shutdown)."""

from __future__ import annotations

import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import get_sessionmaker
from .routes import router
from .research_lab import router as research_router
from .runner import RunnerRegistry
from .ws import ConnectionManager

logging.basicConfig(level=logging.INFO)
# httpx logs every request URL at INFO, and Gemini's API key travels in the query string: never let it reach a log.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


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

