"""episodic memory

Revision ID: b0237f29ee2e
Revises: 2125f4755432
Create Date: 2026-12-20 12:44:21.783704
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy

revision = 'b0237f29ee2e'
down_revision = '2125f4755432'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only the new table (plus the extension it needs) and its indexes: the
    # index/constraint churn autogenerate also proposed here is a false
    # positive from indexes declared by hand in earlier migrations rather
    # than on the ORM models (same situation as fc0027b46107/2125f4755432),
    # not a real schema drift.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('memories',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('world_id', sa.UUID(), nullable=False),
    sa.Column('citizen_id', sa.Integer(), nullable=False),
    sa.Column('tick', sa.Integer(), nullable=False),
    sa.Column('text', sa.String(length=500), nullable=False),
    sa.Column('importance', sa.Integer(), nullable=False),
    sa.Column('embedding', pgvector.sqlalchemy.Vector(384), nullable=True),
    sa.Column('source_event_seq', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_memories_world_citizen', 'memories', ['world_id', 'citizen_id'])
    # Full-text GIN index over the generated memory text (guide §08
    # "Add full-text GIN index for named entities"). Exact (non-HNSW)
    # cosine search is done at query time via pgvector's <=> operator
    # directly on the plain column — "start exact cosine search; add HNSW
    # only after profiling" (guide §08).
    op.execute(
        "CREATE INDEX ix_memories_text_fts ON memories "
        "USING GIN (to_tsvector('english', text))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_memories_text_fts")
    op.drop_index('ix_memories_world_citizen', table_name='memories')
    op.drop_table('memories')
