"""Integration test fixtures. Requires a real Postgres+pgvector reachable at
TEST_DATABASE_URL (default: localhost:5432, matching docker-compose.yml).
The suite creates a uniquely named database, migrates it once, and resets its
tables before each test. It drops only that database after the suite.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid

import pytest
import pytest_asyncio
import subprocess
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+asyncpg://synapse:synapse@localhost:5432/postgres"
)
API_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "apps", "api")


@pytest.fixture(autouse=True)
def disable_real_providers(monkeypatch):
    """The integration suite must never consume the developer's live AI quota."""
    from synapse_api.config import settings
    for name in ("groq_api_key", "gemini_api_key", "anthropic_api_key"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(settings, "mutation_api_token", "")
    monkeypatch.setattr(settings, "require_mutation_auth", False)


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
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=API_DIR,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="session")
def isolated_database_url():
    name = _db_name()
    url = make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    asyncio.run(_create_database(name))
    try:
        _migrate(url)
        yield url
    finally:
        asyncio.run(_drop_database(name))


@pytest_asyncio.fixture
async def database_url(isolated_database_url):
    from synapse_api.models import Base
    url = make_url(isolated_database_url)
    assert url.database and url.database.startswith("synapse_test_")
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE"))
    finally:
        await engine.dispose()
    yield isolated_database_url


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
