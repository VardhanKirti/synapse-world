"""SQLAlchemy ORM models (Postgres schema from the guide's §11, with a few
operational columns added where the guide's column list was a summary rather
than an exhaustive one — e.g. ``commands.kind``/``params``/``error`` are
needed to actually process a command, not just track its status).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBEDDING_DIM = 384  # sentence-transformers all-MiniLM-L6-v2 (guide §08)


class Base(DeclarativeBase):
    pass


class World(Base):
    __tablename__ = "worlds"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scenario_id: Mapped[str] = mapped_column(String(64))
    seed: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|paused|replaying|archived
    tick: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=0)
    config: Mapped[dict] = mapped_column(JSONB)
    parent_world_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    branch_point_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("status in ('running','paused','replaying','archived')", name="world_status_valid"),
    )


class Event(Base):
    __tablename__ = "events"

    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tick: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer)

    __table_args__ = (UniqueConstraint("world_id", "seq", name="events_world_seq_unique"),)


class Snapshot(Base):
    __tablename__ = "snapshots"

    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tick: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_seq: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[dict] = mapped_column(JSONB)
    hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Citizen(Base):
    """Denormalized mirror of each citizen's latest state for direct lookup
    by ``GET /worlds/{id}/citizens/{cid}`` without loading the full snapshot.
    Written alongside snapshots; never the source of truth."""

    __tablename__ = "citizens"

    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tick: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSONB)


class Command(Base):
    __tablename__ = "commands"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("worlds.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|applied|rejected|error
    seq: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tick: Mapped[int | None] = mapped_column(Integer, nullable=True)  # tick its outcome event belongs to; used to replay in order on restart
    error: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("world_id", "idempotency_key", name="commands_world_idempotency_unique"),
        CheckConstraint("status in ('queued','applied','rejected','error')", name="command_status_valid"),
    )


class UsageLedger(Base):
    """AI provider attempt accounting (guide §10). One row per attempt,
    reserved atomically before the provider is called and reconciled after,
    so the budget is never over-committed by two concurrent reservations."""

    __tablename__ = "usage_ledger"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(32))
    world_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    category: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="reserved")  # reserved|committed|failed
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    actual_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status in ('reserved','committed','failed')", name="usage_ledger_status_valid"),
    )


class Memory(Base):
    """Episodic memory tier (guide §08). Generated from committed domain
    events via deterministic templates — never from a paid summarization
    call. ``embedding`` is nullable: if no embedder is configured (or the
    local model can't be loaded), lexical search alone still works."""

    __tablename__ = "memories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    citizen_id: Mapped[int] = mapped_column(Integer)
    tick: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String(500))
    importance: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM), nullable=True)
    source_event_seq: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # "episodic" (default, one row per source event) or "semantic" (a
    # standing fact about ``subject_id``, upserted in place rather than
    # growing a new row every time — guide §08's "local summaries of
    # stable facts, such as trusted partners").
    kind: Mapped[str] = mapped_column(String(16), default="episodic")
    subject_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TrustCounter(Base):
    """Running count of successful trades between an ordered citizen pair,
    the basis for the semantic "trusted partner" fact above. Persisted
    (not kept in process memory) so it survives a runner restart and a
    fact's wording stays consistent with the count that produced it."""

    __tablename__ = "trust_counters"
    __table_args__ = (UniqueConstraint("world_id", "citizen_id", "partner_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    world_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    citizen_id: Mapped[int] = mapped_column(Integer)
    partner_id: Mapped[int] = mapped_column(Integer)
    successful_trades: Mapped[int] = mapped_column(Integer, default=0)
