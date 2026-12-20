"""secondary indexes

Revision ID: 91f6b11a2e48
Revises: f19646ac46b1
Create Date: 2026-12-20 11:44:54.795258
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '91f6b11a2e48'
down_revision = 'f19646ac46b1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Guide §11: "indexes on events(world_id,tick), jobs(status,available_at)".
    # This app has no separate jobs table; the equivalent queue scan is
    # claim_due_commands' WHERE world_id=? AND status='queued' ORDER BY created_at.
    op.create_index("ix_events_world_tick", "events", ["world_id", "tick"])
    op.create_index("ix_commands_world_status_created", "commands", ["world_id", "status", "created_at"])
    op.create_index("ix_snapshots_world_tick", "snapshots", ["world_id", "tick"])


def downgrade() -> None:
    op.drop_index("ix_snapshots_world_tick", table_name="snapshots")
    op.drop_index("ix_commands_world_status_created", table_name="commands")
    op.drop_index("ix_events_world_tick", table_name="events")
