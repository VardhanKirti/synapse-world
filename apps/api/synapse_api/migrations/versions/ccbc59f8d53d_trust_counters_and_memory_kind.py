"""trust counters and memory kind

Revision ID: ccbc59f8d53d
Revises: b0237f29ee2e
Create Date: 2026-12-20 13:19:15.096768
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = 'ccbc59f8d53d'
down_revision = 'b0237f29ee2e'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only the real schema changes: the new trust_counters table (semantic
    # "trusted partner" tier, guide §08) and memories.kind/subject_id so a
    # semantic fact can be told apart from an episodic event and upserted
    # per (citizen, partner) instead of growing a new row every trade. The
    # index/constraint churn autogenerate also proposed here is the same
    # false positive as every prior migration this session (indexes
    # declared by hand in earlier migrations rather than on the ORM
    # models), not real schema drift.
    op.create_table('trust_counters',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('world_id', sa.UUID(), nullable=False),
        sa.Column('citizen_id', sa.Integer(), nullable=False),
        sa.Column('partner_id', sa.Integer(), nullable=False),
        sa.Column('successful_trades', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('world_id', 'citizen_id', 'partner_id'),
    )
    op.add_column('memories', sa.Column('kind', sa.String(length=16), nullable=False, server_default='episodic'))
    op.add_column('memories', sa.Column('subject_id', sa.Integer(), nullable=True))
    op.alter_column('memories', 'kind', server_default=None)


def downgrade() -> None:
    op.drop_column('memories', 'subject_id')
    op.drop_column('memories', 'kind')
    op.drop_table('trust_counters')
