"""Integration test fixtures. Requires a real Postgres+pgvector reachable at
TEST_DATABASE_URL (default: localhost:5432, matching docker-compose.yml).
Each test gets a freshly created, migrated, dropped database so tests never
interfere with each other or with a developer's local data.
"""

from __future__ import annotations

import os
import uuid

import pytest
import pytest_asyncio
import subprocess
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+asyncpg://synapse:synapse@localhost:5432/postgres"
)
API_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "apps", "api")


def _db_name() -> str:
    return f"synapse_test_{uuid.uuid4().hex[:12]}"


async def _create_database(name: str) -> None:
    engine = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await engine.dispose()


async def _drop_database(name: str) -> None:
    engine = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    await engine.dispose()


def _migrate(url: str) -> None:
    # alembic's async env.py calls asyncio.run(), which cannot nest inside
    # pytest-asyncio's already-running loop, so migrate in a subprocess.
    subprocess.run(
        ["alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=API_DIR,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
        text=True,
    )


@pytest_asyncio.fixture
async def database_url():
    name = _db_name()
    await _create_database(name)
    url = ADMIN_URL.rsplit("/", 1)[0] + f"/{name}"
    _migrate(url)
    yield url
    await _drop_database(name)


@pytest_asyncio.fixture
async def sessionmaker(database_url):
    engine = create_async_engine(database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    yield maker
    await engine.dispose()


@pytest_asyncio.fixture
async def app(database_url):
    from synapse_api import db as db_module
    from synapse_api.main import create_app

    db_module.configure(db_module.make_engine(database_url))
    application = create_app()
    async with application.router.lifespan_context(application):
        yield application
    await db_module._engine.dispose()


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
