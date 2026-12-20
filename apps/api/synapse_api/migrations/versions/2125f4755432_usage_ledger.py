"""usage ledger

Revision ID: 2125f4755432
Revises: fc0027b46107
Create Date: 2026-12-20 12:37:13.588154
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '2125f4755432'
down_revision = 'fc0027b46107'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only the new table: the index/constraint churn autogenerate also
    # proposed here is a false positive from indexes declared by hand in
    # earlier migrations rather than on the ORM models (same situation as
    # fc0027b46107 — see its comment), not a real schema drift.
    op.create_table('usage_ledger',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('provider', sa.String(length=32), nullable=False),
    sa.Column('world_id', sa.UUID(), nullable=True),
    sa.Column('category', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('reserved_tokens', sa.Integer(), nullable=False),
    sa.Column('actual_tokens', sa.Integer(), nullable=True),
    sa.Column('estimated_cost_usd', sa.Float(), nullable=False),
    sa.Column('actual_cost_usd', sa.Float(), nullable=True),
    sa.Column('reserved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('settled_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status in ('reserved','committed','failed')", name='usage_ledger_status_valid'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_usage_ledger_provider_reserved_at', 'usage_ledger', ['provider', 'reserved_at'])


def downgrade() -> None:
    op.drop_index('ix_usage_ledger_provider_reserved_at', table_name='usage_ledger')
    op.drop_table('usage_ledger')
