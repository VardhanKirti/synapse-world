"""add command outcome tick

Revision ID: fc0027b46107
Revises: 91f6b11a2e48
Create Date: 2026-12-20 11:47:36.156453
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'fc0027b46107'
down_revision = '91f6b11a2e48'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only the real schema change; autogenerate also proposed dropping the
    # secondary indexes from the previous migration and adding a redundant
    # unique constraint duplicating the (world_id, seq) primary key, both
    # false positives from those indexes not being declared on the ORM model
    # itself — intentionally not applied here.
    op.add_column('commands', sa.Column('tick', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('commands', 'tick')
